@echo off
rem Daily backup: set DB credentials below
mysqldump -upos -pCHANGE_ME restaurant_pos > backup_%date:~-4%%date:~3,2%%date:~0,2%.sql
