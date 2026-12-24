# Pantalla GC9A01 a Raspberry Pi

Prova realitzada amb Debian 13 (Trixie), ARM64 i una pantalla GC9A01 connectada per SPI.

Instal·la les dependències del sistema i crea un entorn Python virtual per evitar el bloqueig PEP 668 de Debian:

```sh
sudo apt install -y python3-dev python3-pip libfreetype6-dev libjpeg-dev build-essential
python3 -m venv --system-site-packages ~/luma-env
source ~/luma-env/bin/activate
python -m pip install --upgrade pip
python -m pip install --upgrade luma.lcd "luma.core[gpio]" pillow
```

Comprova que SPI està disponible (`ls /dev/spidev*`) i executa l'script de prova amb l'entorn virtual:

```sh
~/luma-env/bin/python test_gc9a01.py
```

**Important:** `luma.lcd` no inclou un controlador GC9A01; importar `gc9a01` de `luma.lcd.device` falla. La prova va funcionar després de modificar `test_gc9a01.py`, però el contingut del controlador no forma part de les instruccions disponibles.

Referències: [documentació de luma.lcd](https://luma-lcd.readthedocs.io/en/latest/) (instal·lació, SPI, permisos i controladors compatibles) i [mòdul `venv` de Python](https://docs.python.org/3/library/venv.html).
