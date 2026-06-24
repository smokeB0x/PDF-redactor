Program to redact images in PDFs

must have a photo in the same directory as the program named redacted.png

.py is the source code. .exe is the compiled program.

To compile yourself:

pyinstaller --onefile --windowed --name "PDF Redactor" pdf_redactor_gui.py

Requirements:
pyinstaller
tkinterdnd2
pikepdf
pillow
