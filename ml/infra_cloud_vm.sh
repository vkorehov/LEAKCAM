#!/bin/sh
# One x86 machine in the user's own Google Cloud project for the ML work this ARM machine does slowly (the K230
# compiler nncase is x86 only; here it runs under emulation). Skill ml-cloud-vm.
#
# THE MACHINE ALWAYS STOPS BY ITSELF (user, 2026-11-14: "make sure to autostop machine in few hours"), three ways,
# none of which needs this computer to be on:
#   1. Google stops it MAX_HOURS after each start (--max-run-duration, termination action STOP)
#   2. the machine shuts itself down MAX_HOURS after each boot (its startup script: shutdown -h)
#   3. `run` and `stop` here stop it as soon as the work is done
# A stopped machine costs only its disk (30 GB, cents a month); `delete` removes that too.
#
#   infra_cloud_vm.sh up              make it, or start it again (prints when it will stop)
#   infra_cloud_vm.sh status          every machine of the project, its state and its stop time: run it to be sure
#   infra_cloud_vm.sh push DIR...     copy folders or files into ~/work on the machine
#   infra_cloud_vm.sh run 'COMMAND'   run it there in ~/work, then STOP the machine (KEEP=1 leaves it for more)
#   infra_cloud_vm.sh pull PATH DEST  copy ~/work/PATH back
#   infra_cloud_vm.sh stop | delete   a stopped machine keeps its disk and its setup by itself
# Only this account and project (the user's rule; the machine's default credentials belong to a work account).
# Never upload a picture with a person in it.
set -eu
ACCOUNT=vladislavs.korehovs@gmail.com
PROJECT=project-329ca7a0-00bf-4502-8ff
ZONE=${ZONE:-europe-west4-a}
# GPU=1: the GPU machine (user, 2026-11-18: "train on adequate hardware ... rent vm in gcp"): one NVIDIA L4
# (the project's quota is one GPU), PyTorch + CUDA + driver from Google's Deep Learning image, ~1 USD an hour
if [ -n "${GPU:-}" ]; then
    NAME=leakcam-ml-gpu
    TYPE=${TYPE:-g2-standard-8}      # 8 vCPU, 32 GB, 1 x L4 (24 GB)
    IMAGE="--image-family=pytorch-2-9-cu129-ubuntu-2204-nvidia-580 --image-project=deeplearning-platform-release"
    EXTRA="--maintenance-policy=TERMINATE --boot-disk-size=100GB"
    # GPU=t4: an n1 machine with one T4 (when L4s are sold out: STOCKOUT in all of europe-west4, 2026-11-18)
    if [ "$GPU" = t4 ]; then TYPE=n1-standard-8; EXTRA="$EXTRA --accelerator=type=nvidia-tesla-t4,count=1"; fi
else
    NAME=leakcam-ml
    TYPE=${TYPE:-c3-standard-8}      # 8 x86 cores, 32 GB
    IMAGE="--image-family=debian-12 --image-project=debian-cloud"
    EXTRA="--boot-disk-size=30GB"
fi
MAX_HOURS=${MAX_HOURS:-3}
G="gcloud --account=$ACCOUNT --project=$PROJECT --quiet"

boot_script() {     # runs as root at EVERY boot: the machine's own stop, whatever happens to this computer
    printf '#!/bin/sh\nshutdown -h +%d "leakcam-ml: the %d h limit"\n' $((MAX_HOURS * 60)) "$MAX_HOURS"
}

case "${1:-}" in
up)
    if $G compute instances describe $NAME --zone=$ZONE --format='value(status)' >/dev/null 2>&1; then
        $G compute instances start $NAME --zone=$ZONE
    else
        T=$(mktemp); boot_script > "$T"
        $G compute instances create $NAME --zone=$ZONE --machine-type=$TYPE \
            $IMAGE $EXTRA \
            --max-run-duration=${MAX_HOURS}h --instance-termination-action=STOP \
            --metadata-from-file=startup-script="$T" --no-service-account --no-scopes
        rm -f "$T"
    fi
    echo "up; it stops by itself at most $MAX_HOURS h from now"
    "$0" status ;;
status)
    $G compute instances list \
        --format='table(name,zone.basename(),machineType.basename(),status,scheduling.maxRunDuration.seconds:label=MAX_RUN_S,scheduling.instanceTerminationAction:label=THEN,lastStartTimestamp)' ;;
push)
    shift
    $G compute ssh $NAME --zone=$ZONE --command='mkdir -p ~/work' >/dev/null
    $G compute scp --recurse --zone=$ZONE "$@" $NAME:work/ ;;
run)
    shift
    rc=0
    $G compute ssh $NAME --zone=$ZONE --command="mkdir -p ~/work && cd ~/work && { $*; }" || rc=$?
    [ -n "${KEEP:-}" ] || "$0" stop
    exit $rc ;;
pull)
    $G compute scp --recurse --zone=$ZONE "$NAME:work/$2" "$3" ;;
stop)
    $G compute instances stop $NAME --zone=$ZONE
    "$0" status ;;
delete)
    $G compute instances delete $NAME --zone=$ZONE
    "$0" status ;;
*)
    sed -n '2,22p' "$0"; exit 2 ;;
esac
