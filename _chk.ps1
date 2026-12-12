Start-Sleep -Seconds 6
try { $r = Invoke-WebRequest -Uri "http://127.0.0.1:8765/api/health" -UseBasicParsing -TimeoutSec 10; "HEALTH: $($r.Content)" } catch { "HEALTH: down" }
$procs = Get-CimInstance Win32_Process -Filter "Name='chrome.exe'"
$auto = 0; $user = 0
foreach ($p in $procs) {
    if ($p.CommandLine -match "remote-debugging-port") { $auto++ } else { $user++ }
}
"chrome automation=$auto user=$user total=$($procs.Count)"
