# Progresso da Bambu Lab no OBS

[English](README.md)

Overlay local e em tempo real para impressoras Bambu Lab no OBS. A ponte em Python lê o estado MQTT da impressora pela rede local e serve uma Fonte de navegador transparente com tempo restante, porcentagem, camadas, temperaturas, etapa atual e horário previsto de término.

Também há suporte opcional à luz USB do Farming Simulator: gira ao iniciar, gira/pisca ao concluir e pisca em caso de falha.

## Requisitos

- Windows 10/11
- Python 3.10+
- OBS Studio
- Impressora Bambu Lab com o modo **LAN Only** ativado
- PC e impressora na mesma rede

## Instalação

```powershell
git clone https://github.com/Vincius-Lemos/bambu-lab-obs-print-progress.git
cd bambu-lab-obs-print-progress
python -m pip install -r requirements.txt
```

Rode uma vez:

```powershell
python bambu_bridge.py
```

Na primeira execução será criado `bambu.config.json`. Preencha:

```json
{
  "ip": "192.168.1.100",
  "serial": "NUMERO_DE_SERIE",
  "access_code": "CODIGO_DE_ACESSO_LAN"
}
```

Na A1, abra a tela da impressora e entre em **Configurações → LAN Only**. Essa tela mostra o IP e o código de acesso. O número de série aparece nas informações do dispositivo. Ativar LAN Only pode desativar o acesso pela nuvem/Bambu Handy enquanto o modo estiver ligado.

O arquivo `bambu.config.json` está no `.gitignore`, portanto o código não é enviado ao GitHub.

## Executar

Dê dois cliques em `iniciar-bambu.bat` ou rode:

```powershell
python bambu_bridge.py
```

No OBS, adicione uma **Fonte de navegador** com:

```text
http://127.0.0.1:7788/
```

Tamanho sugerido: `900 × 320`.

## Testar sem impressora

```powershell
python bambu_bridge.py --demo
```

## Iniciar sozinho com o Windows

Rode uma vez no PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar-autostart.ps1
```

Para remover a tarefa:

```powershell
powershell -ExecutionPolicy Bypass -File .\remover-autostart.ps1
```

Não abra `iniciar-bambu.bat` junto com a tarefa agendada. A ponte permite apenas um processo na porta `7788`.

## Luz USB opcional

O `beacon.py` incluído controla no Windows a luz da edição de colecionador do Farming Simulator 22 (`VID 340D`, `PID 1710`).

Ative no `bambu.config.json`:

```json
"beacon": {
  "enabled": true,
  "python": "",
  "script": "beacon.py",
  "start_spin": 10,
  "finish_cycles": 3,
  "finish_spin": 5,
  "finish_flash": 5,
  "fail_flash": 30
}
```

Teste as sequências:

```powershell
python bambu_bridge.py --luz start
python bambu_bridge.py --luz finish
python bambu_bridge.py --luz fail
```

O primeiro estado recebido ao conectar é apenas sincronização e não dispara a luz. Retomar uma impressão pausada também não gera um falso evento de início.

## Privacidade e segurança

- O servidor abre somente em `127.0.0.1`.
- O MQTT fica dentro da rede local.
- O certificado da impressora é autoassinado: a conexão continua criptografada por TLS, mas sem validação por uma autoridade pública.
- Nunca envie `bambu.config.json` ao GitHub.

## Aviso

Projeto comunitário não oficial, sem vínculo ou endosso da Bambu Lab.

## Atribuição e licença

MIT. Consulte [LICENSE](LICENSE). Os comandos da luz são baseados no projeto MIT [duckfullstop/blinkybeacon](https://github.com/duckfullstop/blinkybeacon); veja [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
