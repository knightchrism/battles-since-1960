# Headless screenshots of the OAKOC tool (Edge + Chrome DevTools Protocol). Temporary profile, deleted afterwards.
param([string]$OutDir = "$env:TEMP\oakoc_shots", [string]$Url = 'http://localhost:8086/')
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $OutDir | Out-Null
$edge = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
$prof = Join-Path $env:TEMP ('oakoc_edge_' + [guid]::NewGuid().ToString('N'))
$port = 9339
$p = Start-Process $edge -PassThru -ArgumentList @('--headless=new', "--remote-debugging-port=$port", "--user-data-dir=$prof",
  '--window-size=1600,1000', '--hide-scrollbars', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist',
  '--no-first-run', '--no-default-browser-check', 'about:blank')
$script:ws = $null; $script:msgId = 0
function Cdp($method, $params = @{}) {
  $script:msgId++
  $json = @{ id = $script:msgId; method = $method; params = $params } | ConvertTo-Json -Depth 10 -Compress
  $bytes = [Text.Encoding]::UTF8.GetBytes($json)
  $script:ws.SendAsync([ArraySegment[byte]]$bytes, 'Text', $true, [Threading.CancellationToken]::None).Wait()
  while ($true) {
    $ms = New-Object IO.MemoryStream; $buf = New-Object byte[] 1048576
    do { $r = $script:ws.ReceiveAsync([ArraySegment[byte]]$buf, [Threading.CancellationToken]::None); $r.Wait(); $ms.Write($buf, 0, $r.Result.Count) } until ($r.Result.EndOfMessage)
    $o = [Text.Encoding]::UTF8.GetString($ms.ToArray()) | ConvertFrom-Json
    if ($o.id -eq $script:msgId) { return $o }
  }
}
function Js($expr, $timeoutS = 240) {
  $o = Cdp 'Runtime.evaluate' @{ expression = $expr; awaitPromise = $true; returnByValue = $true; timeout = $timeoutS * 1000 }
  if ($o.result.exceptionDetails) { throw ('JS error: ' + ($o.result.exceptionDetails | ConvertTo-Json -Depth 5 -Compress)) }
  return $o.result.result.value
}
try {
  $t = $null; for ($i = 0; $i -lt 40 -and -not $t; $i++) { Start-Sleep -Milliseconds 500; try { $t = (Invoke-RestMethod "http://127.0.0.1:$port/json") | Where-Object type -eq 'page' | Select-Object -First 1 } catch {} }
  $script:ws = New-Object Net.WebSockets.ClientWebSocket
  $script:ws.ConnectAsync([Uri]$t.webSocketDebuggerUrl, [Threading.CancellationToken]::None).Wait()
  Cdp 'Page.enable' | Out-Null
  Cdp 'Emulation.setDeviceMetricsOverride' @{ width = 1600; height = 1000; deviceScaleFactor = 1; mobile = $false } | Out-Null
  Cdp 'Page.navigate' @{ url = $Url } | Out-Null
  Js 'new Promise(function(res){var n=0;var t=setInterval(function(){n++;if((window.__battlesLoaded&&window.oakoc&&!document.getElementById("okRun").disabled)||n>240){clearInterval(t);res(n);}},250);})' | Out-Null
  $sites = @(
    @{ f = 'oakoc_takurghar.png'; lat = 33.34278; lon = 69.21361; name = 'Takur Ghar (Roberts Ridge), 2002'; obsAt = 'click'; extra = '' },
    @{ f = 'oakoc_takurghar_viewshed.png'; lat = 33.34278; lon = 69.21361; name = 'Takur Ghar (Roberts Ridge), 2002'; obsAt = 'high'; extra = 'observation' },
    @{ f = 'oakoc_wanat.png'; lat = 35.0525; lon = 70.9075; name = 'Battle of Wanat, 2008'; obsAt = 'click'; extra = '' },
    @{ f = 'oakoc_iadrang.png'; lat = 13.58333; lon = 107.71667; name = 'Battle of Ia Drang (LZ X-Ray), 1965'; obsAt = 'click'; extra = '' }
  )
  foreach ($s in $sites) {
    $expr = @'
(async function(){
  var t0 = performance.now();
  oakoc.showTab('tabOakoc');
  oakoc.setPoint(LAT, LON, 'NAME');
  document.getElementById('okObsAt').value = 'OBSAT';
  await oakoc.run();
  var r = oakoc.current();
  if (!r) return 'run failed: ' + document.getElementById('okStatus').innerText;
  if ('EXTRA') {
    ['mcoo'].forEach(function(k){ var c = document.getElementById('okL_' + k); if (c.checked) { c.checked = false; c.dispatchEvent(new Event('change')); } });
    var c = document.getElementById('okL_EXTRA'); c.checked = true; c.dispatchEvent(new Event('change'));
  }
  await new Promise(function(res){ setTimeout(res, 3500); });
  var v = globe.viewer, n = 0;
  await new Promise(function(res){ var t = setInterval(function(){ n++; if ((v.scene.globe.tilesLoaded && n > 8) || n > 120) { clearInterval(t); res(); } }, 250); });
  await new Promise(function(res){ setTimeout(res, 1500); });
  return 'ok ' + ((performance.now() - t0) / 1000).toFixed(1) + ' s; ' + document.getElementById('okStatus').innerText.replace(/\n/g, ' ');
})()
'@
    $expr = $expr.Replace('LAT', [string]$s.lat).Replace('LON', [string]$s.lon).Replace('NAME', $s.name).Replace('OBSAT', $s.obsAt).Replace('EXTRA', $s.extra)
    $res = Js $expr
    $shot = Cdp 'Page.captureScreenshot' @{ format = 'png' }
    [IO.File]::WriteAllBytes((Join-Path $OutDir $s.f), [Convert]::FromBase64String($shot.result.data))
    Write-Host "$($s.f): $res"
  }
} finally {
  if ($script:ws) { try { $script:ws.Dispose() } catch {} }
  try { Stop-Process -Id $p.Id -Force } catch {}
  Get-Process msedge -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like "*$prof*" } | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep 2; Remove-Item -Recurse -Force $prof -ErrorAction SilentlyContinue
}
