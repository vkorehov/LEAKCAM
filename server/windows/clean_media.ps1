# Remove what the tests leave in the LEAKCAM server's media folder (user 2026-11-19: "why you are leaving so many
# images on pc? delete please irrelevant", "keep only few", "always cleanup"; 2015 files, 4.8 GB had piled up).
#   clean_media.ps1 [-Keep N]     N newest checks (media\check: both pictures + shot lines), N newest photo pairs and
#                                 N newest video pairs (media\*-p<cam>.jpg, *-v<cam>.mp4) stay; default 2
# media\base stays whole: the server judges changes against it (check.go). Run by the test harness at every test's end
# (tools/test-runner harness.py Run.finish, phone.py media_cleanup) and by run_tests.py after a batch.
param([int]$Keep = 2)
$ErrorActionPreference = "Stop"
$m = 'C:\hw\leakcam-server\media'
function Newest($glob, $suffix) {
    @(Get-ChildItem $glob -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last $Keep |
      ForEach-Object { $_.Name.Substring(0, $_.Name.Length - $suffix.Length) })
}
$ids = (Newest "$m\check\*-cam0.jpg" '-cam0.jpg') + (Newest "$m\*-p1.jpg" '-p1.jpg') + (Newest "$m\*-v1.mp4" '-v1.mp4')
$gone = @(Get-ChildItem "$m\*.jpg", "$m\*.mp4", "$m\check\*" -File -ErrorAction SilentlyContinue |
          Where-Object { $n = $_.Name; -not ($ids | Where-Object { $n.StartsWith($_ + '-') }) })
$mb = [math]::Round(($gone | Measure-Object Length -Sum).Sum / 1MB, 1)
$gone | Remove-Item -Force
"clean_media: removed $($gone.Count) files ($mb MB), kept $($ids.Count) ids"
