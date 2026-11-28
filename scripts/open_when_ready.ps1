param([int]$Port = 8000, [int]$TimeoutSeconds = 180)
# Polls /api/health and opens the browser once the server answers (used by run.bat).
$url = "http://127.0.0.1:$Port"
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri "$url/api/health" -TimeoutSec 2
        if ($r.StatusCode -eq 200) { Start-Process $url; exit 0 }
    } catch { Start-Sleep -Milliseconds 700 }
}
Write-Host "The server did not answer on $url within $TimeoutSeconds s. Check the messages above."
exit 1
