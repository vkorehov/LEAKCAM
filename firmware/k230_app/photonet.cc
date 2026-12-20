/* The photographer net on the KPU through the nncase runtime: see photonet.h */
#include <cmath>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <istream>
#include <memory>
#include <streambuf>

#include <nncase/runtime/interpreter.h>
#include <nncase/runtime/runtime_op_utility.h>
#include <nncase/runtime/runtime_tensor.h>
#include <nncase/runtime/util.h>

#include "photonet.h"

using namespace nncase;
using namespace nncase::runtime;

extern "C" const uint8_t photonet_kmodel[], photonet_kmodel_end[];   /* photonet_data.c */

namespace {

interpreter *net;
const unsigned NWB = 5, NEXP = 5, NFACE = 3, NCELL = NWB + NEXP + NFACE, NLED = 5;

template <class T> T *host_ptr(runtime_tensor &t, map_access_t acc)
{
    auto buf = t.impl()->to_host().unwrap()->buffer().as_host().unwrap().map(acc).unwrap().buffer();
    return reinterpret_cast<T *>(buf.data());
}

/* a read-only stream over the kmodel's bytes. Through a stream the runtime copies the model into buffers the KPU
 * reaches; from a memory span it ran the caller's pages in place and the KPU read garbage (tests/test013) */
struct membuf : std::streambuf {
    membuf(const uint8_t *p, size_t n)
    {
        char *b = reinterpret_cast<char *>(const_cast<uint8_t *>(p));
        setg(b, b, b + n);
    }
    pos_type seekoff(off_type off, std::ios_base::seekdir dir, std::ios_base::openmode) override
    {
        char *t = dir == std::ios_base::beg ? eback() + off : dir == std::ios_base::cur ? gptr() + off : egptr() + off;
        if (t < eback() || t > egptr())
            return pos_type(off_type(-1));
        setg(eback(), t, egptr());
        return pos_type(t - eback());
    }
    pos_type seekpos(pos_type pos, std::ios_base::openmode m) override { return seekoff(off_type(pos), std::ios_base::beg, m); }
};

unsigned best(const float *v, unsigned n)
{
    unsigned b = 0;
    for (unsigned i = 1; i < n; i++)
        if (v[i] > v[b])
            b = i;
    return b;
}

}  // namespace

int photonet_load(void)
{
    if (net)
        return 0;
    std::unique_ptr<interpreter> it(new interpreter);   /* freed on every failed way out */
    membuf mb(photonet_kmodel, (size_t)(photonet_kmodel_end - photonet_kmodel));
    std::istream is(&mb);
    if (it->load_model(is).is_err()) {
        fprintf(stderr, "photonet: invalid kmodel\n");
        return -1;
    }
    if (it->inputs_size() != 1 || it->outputs_size() != 2) {
        fprintf(stderr, "photonet: %u inputs, %u outputs, not 1 and 2\n", (unsigned)it->inputs_size(),
                (unsigned)it->outputs_size());
        return -1;
    }
    auto in = host_runtime_tensor::create(it->input_desc(0).datatype, it->input_shape(0), hrt::pool_shared);
    if (in.is_err() || it->input_tensor(0, in.unwrap()).is_err() ||
        compute_size(it->input_shape(0)) != 3u * PN_W * PN_H) {
        fprintf(stderr, "photonet: cannot create its input\n");
        return -1;
    }
    for (unsigned i = 0; i < 2; i++) {
        auto out = host_runtime_tensor::create(it->output_desc(i).datatype, it->output_shape(i), hrt::pool_shared);
        if (out.is_err() || it->output_tensor(i, out.unwrap()).is_err()) {
            fprintf(stderr, "photonet: cannot create output %u\n", i);
            return -1;
        }
    }
    net = it.release();
    return 0;
}

void photonet_unload(void)
{
    delete net;
    net = nullptr;
    /* the runtime keeps the freed blocks in a pool of its own (mmz_allocator): without this the model's 2.8 MB stayed
     * taken in /proc/media-mem ("allocate" blocks) after the delete, and the video still found no room (2026-12-20) */
    shrink_memory_pool();
}

int photonet_run(const uint8_t *rgb, struct photonet_out *o)
{
    static const uint8_t led_pct[] = PN_LED_PCT;
    if (!net)
        return -1;
    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    runtime_tensor in = net->input_tensor(0).unwrap();
    memcpy(host_ptr<uint8_t>(in, map_access_::map_write), rgb, 3u * PN_W * PN_H);
    if (hrt::sync(in, sync_op_t::sync_write_back, true).is_err() || net->run().is_err()) {
        fprintf(stderr, "photonet: the KPU run failed\n");
        return -1;
    }
    const float *cells = nullptr, *led = nullptr;
    unsigned ch = 0, cw = 0;
    for (unsigned i = 0; i < 2; i++) {
        runtime_tensor t = net->output_tensor(i).unwrap();
        auto shape = net->output_shape(i);
        size_t n = compute_size(shape);
        if (n == NLED)
            led = host_ptr<float>(t, map_access_::map_read);
        else if (shape.size() == 4 && shape[1] == NCELL) {
            cells = host_ptr<float>(t, map_access_::map_read);
            ch = (unsigned)shape[2], cw = (unsigned)shape[3];
        }
    }
    if (!cells || !led || ch < PN_GRID || cw < PN_GRID) {
        fprintf(stderr, "photonet: the outputs are not the cells map and the LED logits\n");
        return -1;
    }
    /* the cells into the 3 x 3 blocks as the training's adaptive_avg_pool2d: block i covers cells
     * floor(i n / 3) .. ceil((i + 1) n / 3) - 1 */
    for (unsigned by = 0; by < PN_GRID; by++)
        for (unsigned bx = 0; bx < PN_GRID; bx++) {
            float sum[NCELL] = { 0 };
            unsigned y0 = by * ch / PN_GRID, y1 = ((by + 1) * ch + PN_GRID - 1) / PN_GRID;
            unsigned x0 = bx * cw / PN_GRID, x1 = ((bx + 1) * cw + PN_GRID - 1) / PN_GRID;
            for (unsigned k = 0; k < NCELL; k++)
                for (unsigned y = y0; y < y1; y++)
                    for (unsigned x = x0; x < x1; x++) {
                        float v = cells[(k * ch + y) * cw + x];
                        if (!std::isfinite(v)) {      /* a NaN fails every comparison and would read as class 0 */
                            fprintf(stderr, "photonet: a value that is no number\n");
                            return -1;
                        }
                        sum[k] += v;
                    }
            unsigned b = by * PN_GRID + bx;
            o->wb[b] = (uint8_t)best(sum, NWB);
            o->exposure[b] = (uint8_t)best(sum + NWB, NEXP);
            o->facing[b] = (uint8_t)best(sum + NWB + NEXP, NFACE);
        }
    for (unsigned k = 0; k < NLED; k++)
        if (!std::isfinite(led[k])) {
            fprintf(stderr, "photonet: a value that is no number\n");
            return -1;
        }
    o->led = led_pct[best(led, NLED)];
    clock_gettime(CLOCK_MONOTONIC, &t1);
    o->us = (unsigned)((t1.tv_sec - t0.tv_sec) * 1000000 + (t1.tv_nsec - t0.tv_nsec) / 1000);
    return 0;
}

void photonet_input(uint8_t *rgb, unsigned gain_r, unsigned gain_b, float exp)
{
    float k = exp > 0 ? PN_REF_EXP / exp : 1;
    float gain[3] = { gain_r ? 1024.0f / (float)gain_r : 1, 1, gain_b ? 1024.0f / (float)gain_b : 1 };
    for (unsigned c = 0; c < 3; c++) {
        uint8_t lut[256];
        for (unsigned v = 0; v < 256; v++) {
            float lin = powf((float)v / 255.0f, 2.2f) * gain[c] * k;
            lut[v] = (uint8_t)(powf(lin > 1 ? 1 : lin, 1 / 2.2f) * 255.0f + 0.5f);
        }
        uint8_t *p = rgb + (size_t)c * PN_W * PN_H;
        for (unsigned i = 0; i < (unsigned)(PN_W * PN_H); i++)
            p[i] = lut[p[i]];
    }
}
