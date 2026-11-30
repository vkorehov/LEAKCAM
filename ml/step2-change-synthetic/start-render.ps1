# The relight render, then the shader leak series (data_shader_leak_series.py needs the relit shots first), detached:
# survives the ssh session (Win32_Process Create). Both skip finished pictures: rerun after a stop.
$c = 'cmd /c "cd /d C:\hw\LEAKCAM\ml\step2-change-synthetic && C:\hw\tools\mlvenv\Scripts\python.exe -u data_relight_scenes.py --render --jobs 7 > render-pc.log 2>&1 && C:\hw\tools\mlvenv\Scripts\python.exe -u data_shader_leak_series.py --per-scene 4 --jobs 7 > series-pc.log 2>&1"'
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = $c}
"pid $($r.ProcessId) rv $($r.ReturnValue)"
