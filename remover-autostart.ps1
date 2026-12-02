# Desfaz o instalar-autostart.ps1: para a ponte e tira ela da inicializacao.

$tarefa = "Bambu OBS Bridge"

Stop-ScheduledTask -TaskName $tarefa -EA 0
Unregister-ScheduledTask -TaskName $tarefa -Confirm:$false -EA 0

Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
  Where-Object { $_.CommandLine -like "*bambu_bridge*" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -EA 0 }

Write-Host "Tarefa removida e ponte encerrada."
