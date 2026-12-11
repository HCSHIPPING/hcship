# Windows에서 수동으로 데이터를 갱신할 때 사용 (fetch_bptc.py 와 같은 결과)
#   powershell -ExecutionPolicy Bypass -File scripts\fetch_bptc.ps1
param([string]$OperCd = "SKR", [int]$DaysBack = 7, [int]$DaysAhead = 30)

$kst = [TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTime]::UtcNow, "Korea Standard Time")
$s = $kst.AddDays(-$DaysBack); $e = $kst.AddDays($DaysAhead)
$body = "v_time=term&YEAR1=$($s.ToString('yyyy'))&MONTH1=$($s.ToString('MM'))&DAY1=$($s.ToString('dd'))" +
        "&YEAR2=$($e.ToString('yyyy'))&MONTH2=$($e.ToString('MM'))&DAY2=$($e.ToString('dd'))" +
        "&ROCD=ALL&v_oper_cd=$OperCd&ORDER=item2&v_gu=A"
$r = Invoke-WebRequest -UseBasicParsing -Method Post -Uri "https://info.bptc.co.kr/Berth_status_text_servlet_sw_kr" `
     -Body $body -ContentType "application/x-www-form-urlencoded"
$page = [Text.Encoding]::GetEncoding(949).GetString($r.RawContentStream.ToArray())

$cols = "terminal","berth","voyage","vessel","side","operator","eta","ata","work_done","etd","cargo_close","discharge","load","shifting","transship","route","quarantine"
$num = "discharge","load","shifting","transship"; $time = "eta","ata","work_done","etd","cargo_close"
$tbody = [regex]::Match($page, "(?si)<tbody>(.*?)</tbody>").Groups[1].Value
$calls = foreach ($tr in [regex]::Matches($tbody, "(?si)<tr[^>]*>(.*?)</tr>")) {
  $cells = @([regex]::Matches($tr.Groups[1].Value, "(?si)<td[^>]*>(.*?)</td>") | % { [Net.WebUtility]::HtmlDecode(($_.Groups[1].Value -replace "<[^>]+>","")).Trim() })
  if ($cells.Count -lt $cols.Count) { continue }
  $o = [ordered]@{}
  for ($i = 0; $i -lt $cols.Count; $i++) {
    $k = $cols[$i]; $v = $cells[$i]
    if ($num -contains $k) { $o[$k] = if ($v -match '^\d+$') { [int]$v } else { 0 } }
    elseif ($time -contains $k) { $o[$k] = if ($v) { ([DateTime]::ParseExact($v, "yyyy/MM/dd HH:mm", $null)).ToString("yyyy-MM-ddTHH:mm:00+09:00") } else { $null } }
    else { $o[$k] = $v }
  }
  [pscustomobject]$o
}
# 본선 작업률 (메인 페이지 '본선작업현황')
function Get-Iso($v) { if ($v -match '^\d{4}/\d\d/\d\d \d\d:\d\d$') { ([DateTime]::ParseExact($v, "yyyy/MM/dd HH:mm", $null)).ToString("yyyy-MM-ddTHH:mm:00+09:00") } else { $null } }
function Get-Counts($s) { if ($s -match '(\d+)\s*/\s*(\d+)\s*/\s*(\d+)') { [ordered]@{ total = [int]$matches[1]; done = [int]$matches[2]; remain = [int]$matches[3] } } else { $null } }
function Get-VoyKey($v) { $p = "$v".Trim().Split('-'); if ($p.Count -ge 2) { "$($p[0])-$($p[-1])" } else { "$v".Trim() } }
$work = @()
try {
  $m = Invoke-WebRequest -UseBasicParsing "https://info.bptc.co.kr/content/index.jsp"
  $main = [Text.Encoding]::GetEncoding(949).GetString($m.RawContentStream.ToArray())
  foreach ($sec in [regex]::Matches($main, '(?s)<dt><button type="button"><span>([^<]+)</span></button></dt>(.*?)</dl>')) {
    foreach ($li in [regex]::Matches($sec.Groups[2].Value, '(?s)<li class="ship-li">(.*?)</li>')) {
      $x = $li.Groups[1].Value
      $title = [regex]::Match($x, 'class="title">\s*([^<]+?)\s*<'); $name = [regex]::Match($x, '>([^<]*?)\(([A-Z0-9]{2,5})\)</a>')
      if (-not ($title.Success -and $name.Success) -or $name.Groups[2].Value -ne $OperCd) { continue }
      $prog = [regex]::Match($x, 'class="progress[^"]*">\s*(\d+)\s*<span>%')
      $times = @([regex]::Matches($x, '(?s)shiptime">.*?<span>([^<]*)</span>') | % { $_.Groups[1].Value })
      $ops = [regex]::Match($x, '(?s)class="txt2-wr operator">(.*?)</div>').Groups[1].Value
      $spans = @([regex]::Matches($ops, '<span>([^<]*)</span>') | % { $_.Groups[1].Value })
      $work += [pscustomobject][ordered]@{
        terminal = $sec.Groups[1].Value.Trim(); berth = [regex]::Match($x, 'No\.(\d+)').Groups[1].Value
        voyage = $title.Groups[1].Value; vessel = [Net.WebUtility]::HtmlDecode($name.Groups[1].Value).Trim(); operator = $name.Groups[2].Value
        progress = if ($prog.Success) { [int]$prog.Groups[1].Value } else { $null }
        eta = Get-Iso $times[0]; etd = Get-Iso $times[1]
        discharge = Get-Counts $spans[0]; load = Get-Counts $spans[1]
      }
    }
  }
} catch { Write-Warning "work status fetch failed: $_" }
foreach ($c in $calls) {
  $w = $work | ? { (Get-VoyKey $_.voyage) -eq (Get-VoyKey $c.voyage) } | Select-Object -First 1
  $c | Add-Member -NotePropertyName work -NotePropertyValue $(if ($w) { [ordered]@{ progress = $w.progress; discharge = $w.discharge; load = $w.load } } else { $null })
}

$payload = [ordered]@{
  source = "BPTC berth status (T)"; operator = $OperCd
  period = [ordered]@{ from = $s.ToString("yyyy-MM-dd"); to = $e.ToString("yyyy-MM-dd") }
  updated_at = $kst.ToString("yyyy-MM-ddTHH:mm:ss+09:00"); count = @($calls).Count; calls = @($calls); work = @($work)
}
$json = $payload | ConvertTo-Json -Depth 5
$dir = Join-Path $PSScriptRoot "..\data"; New-Item -ItemType Directory -Force $dir | Out-Null
$utf8 = New-Object Text.UTF8Encoding($false)
[IO.File]::WriteAllText((Join-Path $dir "skr.json"), $json, $utf8)
[IO.File]::WriteAllText((Join-Path $dir "skr.js"), "window.BERTH_DATA = $json;`n", $utf8)
"$OperCd : $(@($calls).Count) rows saved, working $(@($work).Count)"
