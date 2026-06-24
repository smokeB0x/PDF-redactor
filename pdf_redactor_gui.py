"""
PDF Image Redactor
Drag and drop a PDF to replace all embedded images with a redacted placeholder.
Place redacted.png in the same folder as this script (or exe).
"""

import tkinter as tk
from tkinter import filedialog, messagebox
import threading
import sys
import os

# ── drag-and-drop support (tkinterdnd2) ───────────────────────────────────────
try:
    import tkinterdnd2 as _dnd
    _DND_AVAILABLE = True
except ImportError:
    _dnd = None
    _DND_AVAILABLE = False

# Base class is TkinterDnD.Tk if available, otherwise plain tk.Tk
_BaseWindow = _dnd.Tk if _DND_AVAILABLE else tk.Tk

# ── locate the placeholder image next to the script / frozen exe ──────────────
def get_base_dir():
    if getattr(sys, "frozen", False):          # PyInstaller bundle
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

BASE_DIR        = get_base_dir()
PLACEHOLDER_IMG = os.path.join(BASE_DIR, "redacted.png")


# ── core redaction logic (pikepdf + Pillow) ───────────────────────────────────
def redact_pdf(input_path: str, log) -> str:
    import pikepdf
    from PIL import Image
    import io

    def make_placeholder(width, height):
        if os.path.exists(PLACEHOLDER_IMG):
            img = Image.open(PLACEHOLDER_IMG).convert("RGB")
            img = img.resize((max(1, int(width)), max(1, int(height))))
        else:
            img = Image.new("RGB", (max(1, int(width)), max(1, int(height))), (180, 180, 180))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        return buf.getvalue()

    output_path = os.path.splitext(input_path)[0] + "_REDACTED.pdf"

    log("Opening PDF…")
    pdf = pikepdf.open(input_path)
    replaced = 0

    for page_num, page in enumerate(pdf.pages, 1):
        if "/Resources" not in page:
            continue
        resources = page["/Resources"]
        if "/XObject" not in resources:
            continue
        xobjects = resources["/XObject"]
        for key in xobjects.keys():
            xobj = xobjects[key]
            if xobj.get("/Subtype") == "/Image":
                width  = int(xobj.get("/Width",  100))
                height = int(xobj.get("/Height", 100))
                jpeg   = make_placeholder(width, height)

                new_img = pikepdf.Stream(pdf, jpeg)
                new_img["/Type"]             = pikepdf.Name("/XObject")
                new_img["/Subtype"]          = pikepdf.Name("/Image")
                new_img["/Width"]            = width
                new_img["/Height"]           = height
                new_img["/ColorSpace"]       = pikepdf.Name("/DeviceRGB")
                new_img["/BitsPerComponent"] = 8
                new_img["/Filter"]           = pikepdf.Name("/DCTDecode")
                xobjects[key] = new_img
                replaced += 1
        log(f"Page {page_num} processed…")

    log(f"Saving — {replaced} image(s) replaced…")
    pdf.save(output_path)
    return output_path, replaced


# ── GUI ───────────────────────────────────────────────────────────────────────
class App(_BaseWindow):
    # colour tokens
    BG        = "#1a1d23"
    PANEL     = "#22262f"
    BORDER    = "#2e3340"
    ACCENT    = "#4a90d9"
    ACCENT_HV = "#5ba3f0"
    TEXT      = "#e8eaf0"
    SUBTEXT   = "#8b90a0"
    SUCCESS   = "#4caf82"
    ERROR     = "#e05c5c"
    WARN      = "#d4a843"

    def __init__(self):
        super().__init__()
        self.title("PDF Image Redactor")
        self.configure(bg=self.BG)
        self.resizable(False, False)
        self._build_ui()
        self._center()
        # register drop target (Windows only, graceful fallback)
        self._setup_drop()

    # ── layout ────────────────────────────────────────────────────────────────
    def _build_ui(self):
        outer = tk.Frame(self, bg=self.BG, padx=24, pady=20)
        outer.pack(fill="both", expand=True)

        # header
        tk.Label(outer, text="PDF Image Redactor",
                 bg=self.BG, fg=self.TEXT,
                 font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(outer, text="Replaces all embedded images with a redacted placeholder.",
                 bg=self.BG, fg=self.SUBTEXT,
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 14))

        # drop zone
        self.drop_frame = tk.Frame(outer, bg=self.PANEL,
                                   highlightbackground=self.BORDER,
                                   highlightthickness=2,
                                   width=420, height=150)
        self.drop_frame.pack(fill="x")
        self.drop_frame.pack_propagate(False)

        self.drop_label = tk.Label(self.drop_frame,
                                   text="⬇  Drop a PDF here\nor click to browse",
                                   bg=self.PANEL, fg=self.SUBTEXT,
                                   font=("Segoe UI", 11),
                                   justify="center", cursor="hand2")
        self.drop_label.place(relx=0.5, rely=0.5, anchor="center")
        self.drop_frame.bind("<Button-1>", lambda e: self._browse())
        self.drop_label.bind("<Button-1>", lambda e: self._browse())

        # placeholder status
        ph_exists = os.path.exists(PLACEHOLDER_IMG)
        ph_color  = self.SUCCESS if ph_exists else self.WARN
        ph_text   = (f"✔  redacted.png found" if ph_exists
                     else "⚠  redacted.png not found — grey box will be used instead")
        tk.Label(outer, text=ph_text, bg=self.BG, fg=ph_color,
                 font=("Segoe UI", 8)).pack(anchor="w", pady=(8, 0))

        # log box
        tk.Label(outer, text="Log", bg=self.BG, fg=self.SUBTEXT,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(14, 2))

        log_frame = tk.Frame(outer, bg=self.BORDER, padx=1, pady=1)
        log_frame.pack(fill="x")

        self.log_text = tk.Text(log_frame, height=7, width=56,
                                bg=self.PANEL, fg=self.TEXT,
                                font=("Consolas", 9),
                                relief="flat", state="disabled",
                                insertbackground=self.TEXT,
                                selectbackground=self.ACCENT)
        self.log_text.pack(fill="both")

        # progress bar (canvas-based, no ttk needed)
        self.progress_canvas = tk.Canvas(outer, height=4,
                                         bg=self.BORDER, highlightthickness=0)
        self.progress_canvas.pack(fill="x", pady=(6, 0))
        self._progress_bar = self.progress_canvas.create_rectangle(
            0, 0, 0, 4, fill=self.ACCENT, width=0)

        # status label
        self.status_var = tk.StringVar(value="Ready — waiting for a PDF.")
        tk.Label(outer, textvariable=self.status_var,
                 bg=self.BG, fg=self.SUBTEXT,
                 font=("Segoe UI", 8)).pack(anchor="w", pady=(4, 0))

    def _center(self):
        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        sw   = self.winfo_screenwidth()
        sh   = self.winfo_screenheight()
        self.geometry(f"+{(sw - w) // 2}+{(sh - h) // 2}")

    # ── drag-and-drop (tkinterdnd2 if available, else browse-only) ───────────
    def _setup_drop(self):
        if not _DND_AVAILABLE:
            return
        self.drop_frame.drop_target_register("DND_Files")
        self.drop_frame.dnd_bind("<<Drop>>", self._on_drop)

    def _on_drop(self, event):
        path = event.data.strip().strip("{}")
        if path.lower().endswith(".pdf"):
            self._start_redaction(path)
        else:
            self._log("⚠  Dropped file is not a PDF.", self.WARN)

    # ── file picker ───────────────────────────────────────────────────────────
    def _browse(self):
        path = filedialog.askopenfilename(
            title="Select PDF",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")]
        )
        if path:
            self._start_redaction(path)

    # ── redaction thread ──────────────────────────────────────────────────────
    def _start_redaction(self, path):
        self._clear_log()
        self._set_drop_state("busy")
        self._set_progress(0.05)
        self.status_var.set(f"Processing: {os.path.basename(path)}")
        threading.Thread(target=self._run, args=(path,), daemon=True).start()

    def _run(self, path):
        try:
            output, count = redact_pdf(path, self._log)
            self.after(0, self._done, output, count)
        except Exception as exc:
            self.after(0, self._error, str(exc))

    def _done(self, output, count):
        self._set_progress(1.0)
        self._log(f"✔  Done! {count} image(s) replaced.", self.SUCCESS)
        self._log(f"   Saved → {os.path.basename(output)}", self.SUCCESS)
        self.status_var.set("Complete — file saved next to the original.")
        self._set_drop_state("idle")

    def _error(self, msg):
        self._set_progress(0)
        self._log(f"✘  Error: {msg}", self.ERROR)
        self.status_var.set("Failed — see log for details.")
        self._set_drop_state("idle")
        messagebox.showerror("Redaction failed", msg)

    # ── helpers ───────────────────────────────────────────────────────────────
    def _log(self, msg, color=None):
        def _insert():
            self.log_text.configure(state="normal")
            tag = f"c{id(color)}"
            self.log_text.tag_configure(tag, foreground=color or self.TEXT)
            self.log_text.insert("end", msg + "\n", tag)
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        self.after(0, _insert)

    def _clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _set_progress(self, fraction):
        def _update():
            self.progress_canvas.update_idletasks()
            w = self.progress_canvas.winfo_width()
            self.progress_canvas.coords(self._progress_bar, 0, 0, w * fraction, 4)
        self.after(0, _update)

    def _set_drop_state(self, state):
        if state == "busy":
            self.drop_frame.configure(highlightbackground=self.ACCENT)
            self.drop_label.configure(text="⏳  Processing…", fg=self.ACCENT)
        else:
            self.drop_frame.configure(highlightbackground=self.BORDER)
            self.drop_label.configure(text="⬇  Drop a PDF here\nor click to browse",
                                      fg=self.SUBTEXT)


# ── entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = App()
    app.mainloop()
