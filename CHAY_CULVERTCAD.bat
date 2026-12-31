@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ====================================================
echo   Dang khoi chay CulvertCAD Pro tai http://127.0.0.1:8501
echo   (Giu cua so nay mo trong khi su dung phan mem)
echo ====================================================
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
pause
