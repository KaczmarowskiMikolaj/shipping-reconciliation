"""Windows desktop interface for Shipping Reconciliation."""

import os
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, ttk

from read_orders import InputError, parse_timestamp, reconcile


SAMPLE_DIR = Path(__file__).resolve().parent / "data"
SAMPLE_TIME = "2026-12-30T08:00:00+00:00"
CSV_TYPES = [("Pliki CSV", "*.csv"), ("Wszystkie pliki", "*.*")]


class ShippingApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Shipping Reconciliation")
        self.root.geometry("740x480")
        self.root.minsize(630, 440)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.last_report = None
        self.path_vars = [tk.StringVar(root) for _ in range(3)]
        self.reference = tk.StringVar(root)
        self.status = tk.StringVar(root, value="Wybierz dwa eksporty CSV i miejsce zapisu raportu.")
        self.controls = []
        self.build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def build_ui(self):
        frame = ttk.Frame(self.root, padding=24)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        self.frame = frame

        ttk.Label(frame, text="Kontrola wysyłek", font=("Segoe UI", 22, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            frame, text="Porównaj zamówienia sklepu z wysyłkami magazynu.",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(3, 14))

        self.add_path_row(2, 0, "Eksport zamówień", "Wybierz CSV")
        self.add_path_row(4, 1, "Eksport wysyłek", "Wybierz CSV")
        self.add_path_row(6, 2, "Raport wynikowy", "Zapisz jako")

        ttk.Label(frame, text="Czas kontroli ISO 8601 (opcjonalnie, domyślnie teraz UTC)").grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(8, 2)
        )
        reference_entry = ttk.Entry(frame, textvariable=self.reference)
        reference_entry.grid(row=9, column=0, columnspan=2, sticky="ew")
        self.controls.append((reference_entry, "normal"))

        buttons = ttk.Frame(frame)
        buttons.grid(row=10, column=0, columnspan=2, sticky="ew", pady=(16, 10))
        buttons.columnconfigure(2, weight=1)
        sample_button = ttk.Button(buttons, text="Wczytaj przykład", command=self.load_sample)
        sample_button.grid(row=0, column=0, padx=(0, 8))
        self.open_button = ttk.Button(buttons, text="Otwórz folder raportu", command=self.open_folder)
        self.open_button.grid(row=0, column=1)
        self.open_button.configure(state="disabled")
        run_button = ttk.Button(buttons, text="Generuj raport", command=self.start_report)
        run_button.grid(row=0, column=3)
        self.controls.extend([(sample_button, "normal"), (run_button, "normal")])

        self.status_label = ttk.Label(frame, textvariable=self.status, wraplength=650)
        self.status_label.grid(row=11, column=0, columnspan=2, sticky="w")
        frame.bind("<Configure>", self.resize_status)

    def add_path_row(self, row, index, label, button_text):
        ttk.Label(self.frame, text=label).grid(row=row, column=0, sticky="w", pady=(6, 2))
        entry = ttk.Entry(self.frame, textvariable=self.path_vars[index], state="readonly")
        entry.grid(row=row + 1, column=0, sticky="ew", padx=(0, 8))
        button = ttk.Button(self.frame, text=button_text, command=lambda: self.choose_path(index))
        button.grid(row=row + 1, column=1, sticky="ew")
        self.controls.append((button, "normal"))

    def resize_status(self, event):
        self.status_label.configure(wraplength=max(200, event.width - 48))

    def choose_path(self, index):
        if index == 2:
            path = filedialog.asksaveasfilename(
                parent=self.root, initialfile="exceptions.csv",
                defaultextension=".csv", filetypes=CSV_TYPES,
            )
        else:
            path = filedialog.askopenfilename(parent=self.root, filetypes=CSV_TYPES)
        if path:
            self.path_vars[index].set(path)

    def load_sample(self):
        self.path_vars[0].set(str(SAMPLE_DIR / "orders.csv"))
        self.path_vars[1].set(str(SAMPLE_DIR / "shipments.csv"))
        self.reference.set(SAMPLE_TIME)
        self.status.set("Wczytano dane przykładowe. Wybierz miejsce zapisu raportu.")

    def start_report(self):
        paths = [value.get().strip() for value in self.path_vars]
        if not paths[0] or not paths[1]:
            self.status.set("Wybierz oba pliki wejściowe CSV.")
            return
        if not paths[2]:
            self.choose_path(2)
            paths[2] = self.path_vars[2].get()
            if not paths[2]:
                return
        try:
            entered_time = self.reference.get().strip()
            reference_time = (
                parse_timestamp(entered_time, "Czas kontroli") if entered_time
                else datetime.now(timezone.utc)
            )
        except InputError:
            self.status.set("Podaj czas ze strefą, np. 2026-12-30T08:00:00+00:00.")
            return

        orders, shipments, output = (Path(path) for path in paths)
        self.last_report = None
        self.set_busy(True)
        self.status.set("Porównuję zamówienia z wysyłkami…")
        future = self.executor.submit(reconcile, orders, shipments, output, reference_time)
        self.root.after(70, self.finish_report, future, output)

    def finish_report(self, future, output):
        if not future.done():
            self.root.after(70, self.finish_report, future, output)
            return
        try:
            count = future.result()
        except PermissionError:
            self.status.set("Brak dostępu do pliku. Zamknij plik w Excelu i sprawdź folder zapisu.")
        except (InputError, OSError) as error:
            self.status.set(f"Błąd: {error}")
        else:
            self.last_report = output
            self.status.set(f"Raport zapisany. Liczba rozbieżności: {count}.\n{output}")
        finally:
            self.set_busy(False)

    def set_busy(self, busy):
        self.busy = busy
        for control, state in self.controls:
            control.configure(state="disabled" if busy else state)
        self.open_button.configure(state="normal" if self.last_report and not busy else "disabled")

    def open_folder(self):
        if self.last_report:
            try:
                os.startfile(str(self.last_report.resolve().parent))
            except OSError as error:
                self.status.set(f"Błąd otwierania folderu: {error}")

    def close(self):
        if self.busy:
            self.status.set("Trwa generowanie raportu. Zamknij okno po zakończeniu operacji.")
            return
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    ShippingApp(root)
    root.mainloop()
