# Pantalla GC9A01 a Raspberry Pi

La pantalla és opcional. Mostra una lent blava en repòs, escolta, processament
i reproducció; indica errors o desconnexió en ambre. La veu continua si la
pantalla està desactivada o falla. No s'envien àudio ni text a la pantalla.

En processar una petició, tres punts de llum orbiten dins la lent. En
reproduir una resposta, tres anells concèntrics surten del centre cap enfora;
amb el volum creixen, s'engruixeixen i s'il·luminen, i continuen movent-se
durant les pauses. Les transicions són suaus.

## Connexions

Configuració utilitzada a la prova amb Debian 13, ARM64 i Python 3.13:

| Senyal | Raspberry Pi |
| --- | --- |
| SPI SCLK | GPIO 11, pin físic 23 |
| SPI MOSI | GPIO 10, pin físic 19 |
| SPI CS | CE0 / GPIO 8, pin físic 24 |
| DC | GPIO 25, pin físic 22 |
| Reset | GPIO 27, pin físic 13 |
| Retroil·luminació | GPIO 18, pin físic 12 |

Connecta també l'alimentació i la massa segons les especificacions del mòdul,
i habilita SPI a la Raspberry Pi. Els valors per defecte són SPI 0/0, mode 0,
32 MHz i pantalla de 240 × 240 píxels.

## Instal·lació i configuració

Després d'actualitzar els helpers i desplegar una versió que inclogui aquesta
funció, configura primer la veu segons la [guia de veu](./entrada-de-veu.md).
Amb la central disponible, activa la pantalla:

```sh
sudo python3 /usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py \
  --wake-word-model /usr/local/lib/mina-deploy/models/mina.onnx \
  --display
```

El bootstrap reutilitza la configuració protegida de veu existent. Instal·la
les dependències de pantalla i afegeix els grups suplementaris `spi` i `gpio`
només a la unitat de veu, sense modificar els grups del compte. Si una
dependència o un grup no està disponible, informa de l'error i continua amb la
veu; la pantalla pot quedar desactivada.

Els paràmetres `--display-spi-bus`, `--display-spi-device`, `--display-dc`,
`--display-reset`, `--display-backlight` i `--display-baudrate` permeten
ajustar la configuració. Es conserven en el fitxer de configuració de veu per
als desplegaments posteriors. Els pins són números GPIO BCM.

El controlador és [Adafruit CircuitPython RGB Display](https://github.com/adafruit/Adafruit_CircuitPython_RGB_Display),
amb llicència MIT; també s'utilitzen Blinka, Pillow, `gpiod` i `spidev`. La
prova física independent amb Adafruit va mostrar blau i vermell a la pantalla;
els nous patrons visuals, el rendiment de renderització, el funcionament de la
integració completa i la latència de veu encara s'han de verificar a la Pi.

## Comprovacions i desactivació

```sh
ls -l /dev/spidev0.0 /dev/gpiochip*
systemctl show -p SupplementaryGroups mina-voice-input.service
sudo tail -f /var/log/mina/service.log
```

Comprova la connexió i els permisos `spi`/`gpio` si el registre indica un error
de pantalla. Tanca altres processos que utilitzin els mateixos pins o SPI. Un
error d'inicialització o de renderització s'enregistra i no ha d'aturar la veu.

Per desactivar la pantalla i retirar l'accés suplementari de la unitat:

```sh
sudo python3 /usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py \
  --wake-word-model /usr/local/lib/mina-deploy/models/mina.onnx \
  --no-display
```

El bootstrap atura el servei i comprova de nou la central abans d'engegar-lo;
si aquesta comprovació falla, el deixa deshabilitat. Revisa el registre abans
de tornar-lo a habilitar.

La biblioteca `luma.lcd` utilitzada en proves anteriors no inclou per si sola
un controlador GC9A01. L'exemple de controlador d'origen desconegut no s'ha
reutilitzat.
