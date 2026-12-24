#!/bin/bash

echo "Install a Self Hosted Wake Server"
echo "Install now Requirements"
echo "I am from germany-sorry for my bad English"

sudo -s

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

wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/version.txt

echo "that was for Updates relevant"

wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/authmethods.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/db.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/extras.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_seed.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_v6.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/migrate_v8.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/support.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/wakecrypt.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/autocert.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/dump.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/guard.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_v2.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_v7.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/news.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/update.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/check_texts.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/encrypt_existing.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_v5.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/matrix_out.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/stats.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/v11.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/wake.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/configurate.py
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/language_v8.py

echo "that was now all Python Files"
echo "i spend 35 minutes to write the wget command a lot times and it was only the beginning!"
echo "now we get the .js and .css files"

cd ./static

wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/v11.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/common.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/account.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/bell.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/import.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/auth.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/flowui.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/v6.css
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/support.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/personal.js
echo "you do not wanna see me write this code"
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/v7.css
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/login.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/namecheck.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/scan.js
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/retro.css
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/jsQR.js

echo "and i not wanne that you see me wirte this code"
echo "now the .html files"

cd ..

wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/index.html

cd ./ui

wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/gov.html
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/personal.html
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/auth.html
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/account.html

cd ..
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/icon.png

cd ./tools
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/check_texts.py

cd ..
cd ./icons
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/icon.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/menu_account.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/menu_auth.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_matrix.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_nfc.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_otplist.png
echo "yeah i have install a python and pngs even if i say last time i download now html"
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_pasqr.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_passkey.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_password.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_qrlist.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_rss.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_totp.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/m_usb.png
wget https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/site.png

echo "official i must wget the changelogs now too!"
echo "but i do not wanna,for noe,maybe soon!"

cd ..

sudo wget -O /etc/systemd/system/wake.service https://raw.githubusercontent.com/Change-Goose/wake/refs/heads/main/wake.service
sudo systemctl daemon-reload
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
sudo systemctl restart wake.service

echo "Congratiolations"
echo "You have install a Wake Server"
