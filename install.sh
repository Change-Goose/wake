#!/bin/bash

echo "Install a Self Hosted Wake Server"
echo "Install now Requirements"
echo "I am from germany-sorry for my bad English"

sudo apt update -y

sudo apt install python3 -y
sudo apt install python3-flask -y
sudo apt install python3-cheroot -y
sudo apt install python3-bcrypt -y
sudo apt install python3-pyotp -y
sudo apt install python3-segno -y
sudo apt install python3-fido2 -y
sudo apt install python3-matrix-nio -y
sudo apt install python3-cryptography -y

echo "do someone read this?"
echo "Now we create folders!"

sudo mkdir -p /.wake
cd /.wake
sudo mkdir -p ./ui
sudo mkdir -p ./tools
sudo mkdir -p ./static
sudo mkdir -p ./icons
sudo mkdir -p ./changelogs
sudo mkdir -p ./captcha

echo "Now we install the Files"
echo "This .sh code is written by Human and is longer tha the Epstein Files"

sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/version.txt

sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/closed.html

echo "that was for Updates and for Private Server relevant"

sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/authmethods.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/db.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/extras.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_seed.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_v6.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/migrate_v8.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/support.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/wakecrypt.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/autocert.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/dump.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/guard.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_v2.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_v7.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/news.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/update.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/check_texts.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/encrypt_existing.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_v5.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/matrix_out.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/stats.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/v11.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/wake.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/configurate.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/migrate_v8.py
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/congig.json
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/gov_config.json

echo "that was now all Python Files"
echo "i spend 35 minutes to write the sudo wget -O  command a lot times and it was only the beginning!"
echo "now we get the .js and .css files"

cd ./static

sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/v11.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/common.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/account.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/bell.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/import.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/auth.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/flowui.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/v6.css
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/support.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/personal.js
echo "you do not wanna see me write this code"
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/v7.css
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/login.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/namecheck.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/scan.js
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/retro.css
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/jsQR.js

echo "and i not wanne that you see me wirte this code"
echo "now the .html files"

cd ..

sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/index.html

cd ./ui

sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/gov.html
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/personal.html
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/auth.html
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/account.html

cd ..
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/icon.png

cd ./tools
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/check_texts.py

cd ..
cd ./icons
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/icon.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/menu_account.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/menu_auth.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/menu_personal.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_matrix.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_nfc.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_otplist.png
echo "yeah i have install a python and pngs even if i say last time i download now html"
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_pasqr.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_passkey.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_password.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_qrlist.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_rss.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_totp.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_usb.png
sudo wget -O  https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/site.png

echo "official i must sudo wget -O  the changelogs now too!"
echo "but i do not wanna,for noe,maybe soon!"

cd ..

sudo sudo wget -O  -O /etc/systemd/system/wake.service https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/wake.service
sudo systemctl daemon-reload
systemctl enable wake.service
sudo systemctl restart wake.service

python3 language_seed.py
python3 language_v6.py
python3 language_v8.py
python3 language_v2.py
python3 language_v7.py
python3 language_v5.py

python3 encrypt_existing.py

python3 configurate.py

sudo systemctl daemon-reload
systemctl enable wake.service
sudo systemctl restart wake.service

echo "Congratiolations"
echo "You have install a Wake Server"
