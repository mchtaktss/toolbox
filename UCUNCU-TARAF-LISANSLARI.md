# Üçüncü taraf lisansları

Toolbox aşağıdaki açık kaynak bileşenleri kullanır. Sürümler, 1.4.1 kurulum dosyasının içindekilerdir. Her bileşenin hakkı kendi sahiplerine aittir ve kendi lisansıyla dağıtılır.

| Bileşen | Sürüm | Lisans | Kaynak |
| --- | --- | --- | --- |
| PyMuPDF ve MuPDF | 2.3 | AGPL-3.0 (ya da Artifex ticari lisansı) | https://github.com/pymupdf/PyMuPDF |
| PySide6, Shiboken6 ve Qt 6 | 6.12.1 | LGPL-3.0, GPL-2.0 ya da GPL-3.0 | https://pyside.org |
| Pillow | 13.0.0 | MIT-CMU | https://github.com/python-pillow/Pillow |
| python-docx | 1.2.0 | MIT | https://github.com/python-openxml/python-docx |
| openpyxl | 3.1.5 | MIT | https://openpyxl.readthedocs.io |
| et_xmlfile | 2.0.0 | MIT | https://foss.heptapod.net/openpyxl/et_xmlfile |
| lxml | 6.2.1 | BSD-3-Clause | https://lxml.de |
| qrcode | 8.2 | BSD | https://github.com/lincolnloop/python-qrcode |
| Send2Trash | 2.2.0 | BSD-3-Clause | https://github.com/arsenetar/send2trash |
| psutil | 7.2.2 | BSD-3-Clause | https://github.com/giampaolo/psutil |
| typing_extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions |
| PyAudioWPatch ve PortAudio | 0.2.12.9 | Apache-2.0 ve MIT | https://github.com/s0d3s/PyAudioWPatch |
| PyWinRT (winrt-*) | 4.2.1 | MIT | https://github.com/pywinrt/pywinrt |
| FFmpeg (Qt Multimedia ile gelir) | Qt 6.12.1 içindeki | LGPL-2.1 | https://ffmpeg.org |
| Python | 3.11.9 | PSF-2.0 | https://www.python.org |
| OpenSSL | 3 | Apache-2.0 | https://www.openssl.org |
| PyInstaller (başlatıcı) | 6.22.3 | GPL-2.0, paketlenen programlar için istisnalı | https://pyinstaller.org |

Pakette ayrıca Microsoft Visual C++ çalışma zamanı dosyaları bulunur; bunlar Microsoft'un kendi koşullarına tabidir. Qt Virtual Keyboard modülü yalnız GPL-3.0 (ya da ticari lisans) ile sunulur.

## Pakette bulunmayanlar

[Argus](https://github.com/Ray-lea/Argus) (AGPL-3.0) ayrı bir programdır. Toolbox onun kodunu ya da dosyalarını içermez; yalnız kuruluysa açar, değilse kullanıcının onayıyla winget üzerinden kurdurur.
