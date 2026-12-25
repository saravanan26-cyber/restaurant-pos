@echo off
pip install pyinstaller
pyinstaller --noconfirm --windowed --name RestaurantPOS --collect-all PySide6 app\main.py
