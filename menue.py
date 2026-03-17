import tkinter as tk
from tkinter import messagebox, ttk
import threading
import time
import socket
import webbrowser
import requests

# ================== KONFIG ==================
API_BASE = "https://example.execute-api.region.amazonaws.com"
APP_PORT = 5000
STATUS_POLL_SECS = 2
OPEN_TIMEOUT_SECS = 180
PRICE_PER_DAY_EUR = 1.99 
# ============================================


# ---------- HTTP-Client API-Gateway ----------
def api_start(repo_url: str, days: int = 7, name: str = "EC2App-Docker"):
    url = f"{API_BASE}/start"
    r = requests.post(url, json={"repo_url": repo_url, "days": days, "name": name}, timeout=30)
    r.raise_for_status()
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(data)
    return data["instance_id"]

def api_status(instance_id: str):
    url = f"{API_BASE}/status"
    r = requests.get(url, params={"instance_id": instance_id}, timeout=20)
    r.raise_for_status()
    return r.json()

def api_stop(instance_id: str):
    url = f"{API_BASE}/stop"
    r = requests.post(url, json={"instance_id": instance_id}, timeout=20)
    r.raise_for_status()
    return r.json()


# ---------- Abfrage ----------
def can_connect(host, port, timeout=2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


# ---------- Tkinter GUI ----------
class EC2AppLauncher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AWS EC2 App Launcher")
        self.geometry("560x640")
        self.configure(bg="#0d1117")

        # State
        self.repo_var = tk.StringVar(value="")
        self.days_var = tk.IntVar(value=7)
        self.payment_done = False
        self.current_instance_id = None
        self.current_instance_ip = None
        self.polling = False

        self._build_ui()
        # Tage -> Preis neu berechnen + Payment zurücksetzen
        self.days_var.trace_add("write", self._on_days_changed)

    # ---------- UI ----------
    def _build_ui(self):
        fg = "#e6edf3"
        subfg = "#9da7b1"
        accent = "#ff9900"

        hdr = tk.Label(self, text="EC2 App Deployment",
                       bg="#0d1117", fg=fg, font=("Segoe UI", 16, "bold"))
        hdr.pack(pady=(14, 6))

        sub = tk.Label(self, text="Starte eine App aus einem GitHub-Repo auf EC2",
                       bg="#0d1117", fg=subfg)
        sub.pack(pady=(0, 12))

        frm = tk.Frame(self, bg="#0d1117")
        frm.pack(pady=6)

        tk.Label(frm, text="GitHub Repository URL",
                 bg="#0d1117", fg=fg).grid(row=0, column=0, sticky="w", padx=6, pady=(4, 2))
        tk.Entry(frm, textvariable=self.repo_var, width=52, relief="groove")\
            .grid(row=1, column=0, columnspan=2, padx=6)

        tk.Label(frm, text="Laufzeit (Tage)",
                 bg="#0d1117", fg=fg).grid(row=2, column=0, sticky="w", padx=6, pady=(10, 2))
        tk.Spinbox(frm, from_=1, to=90, textvariable=self.days_var, width=8, relief="groove")\
            .grid(row=3, column=0, sticky="w", padx=6)

        # Preis-Anzeige
        self.price_label = tk.Label(frm, text=self._price_text(),
                                    bg="#0d1117", fg=accent, font=("Segoe UI", 11, "bold"))
        self.price_label.grid(row=3, column=1, sticky="e", padx=6)

        # Buttons
        btnfrm = tk.Frame(self, bg="#0d1117")
        btnfrm.pack(pady=12)

        self.pay_btn = tk.Button(
            btnfrm, text="Bezahlen",
            command=self._open_inline_payment, width=14,
            bg=accent, fg="black", activebackground="#ffa31a", relief="flat"
        )
        self.pay_btn.grid(row=0, column=0, padx=6, pady=4)

        self.start_btn = tk.Button(
            btnfrm, text="Instanz starten",
            command=self.launch_instance_threaded, width=16,
            state="disabled", bg="#238636", fg="white", activebackground="#2ea043", relief="flat"
        )
        self.start_btn.grid(row=0, column=1, padx=6, pady=4)

        self.stop_btn = tk.Button(
            btnfrm, text="Instanz stoppen",
            command=self.stop_instance_threaded, width=14,
            bg="#b62324", fg="white", activebackground="#da3633", relief="flat"
        )
        self.stop_btn.grid(row=0, column=2, padx=6, pady=4)

        self.status_btn = tk.Button(
            btnfrm, text="Status prüfen",
            command=self.check_status_threaded, width=14,
            bg="#30363d", fg=fg, activebackground="#3a3f46", relief="flat"
        )
        self.status_btn.grid(row=0, column=3, padx=6, pady=4)

        # Status + Log
        self.status_label = tk.Label(self, text="",
                                     anchor="w", justify="left",
                                     bg="#0d1117", fg=fg)
        self.status_label.pack(pady=(4, 6), fill="x", padx=10)

        self.log_text = tk.Text(self, width=72, height=20,
                                bg="#161b22", fg=fg, insertbackground=fg, relief="flat")
        self.log_text.pack(padx=10, pady=(0, 10))

        foot = tk.Label(self,
                        text="Hinweis: Es kann ein paar Minuten dauern, bis die App erreichbar ist.",
                        bg="#0d1117", fg=subfg)
        foot.pack(pady=(0, 10))

    # ---------- Preis & Payment ----------
    def _price_text(self):
        days = max(1, int(self.days_var.get() or 1))
        total = days * PRICE_PER_DAY_EUR
        return f"Preis: {total:,.2f} €"

    def _on_days_changed(self, *_):
        # Preis neu anzeigen & Payment zurücksetzen
        self.price_label.config(text=self._price_text())
        if self.payment_done:
            self.payment_done = False
            self.start_btn.config(state="disabled")
            self.pay_btn.config(state="normal")
            self.log("Laufzeit geändert → bitte erneut bezahlen.")

    def _open_inline_payment(self):
        # kleines In-App „Zahlen“-Fenster
        pay_win = tk.Toplevel(self)
        pay_win.title("Bezahlen")
        pay_win.configure(bg="#0d1117")
        pay_win.resizable(False, False)

        fg = "#e6edf3"
        subfg = "#9da7b1"

        tk.Label(pay_win, text="Zahlung bestätigen",
                 bg="#0d1117", fg=fg, font=("Segoe UI", 12, "bold")).pack(pady=(12, 6), padx=12)
        tk.Label(pay_win, text=self._price_text(), bg="#0d1117", fg="#ff9900",
                 font=("Segoe UI", 11, "bold")).pack(pady=(0, 10))

        tk.Label(pay_win,
                 text="(Demo-Zahlung ohne echte Abbuchung)",
                 bg="#0d1117", fg=subfg).pack(pady=(0, 10))

        btns = tk.Frame(pay_win, bg="#0d1117"); btns.pack(pady=(0, 12))
        tk.Button(btns, text="Zahlung durchführen", width=18,
                  command=lambda: self._confirm_payment(pay_win),
                  bg="#238636", fg="white", relief="flat",
                  activebackground="#2ea043").grid(row=0, column=0, padx=6)
        tk.Button(btns, text="Abbrechen", width=12,
                  command=pay_win.destroy,
                  bg="#30363d", fg=fg, relief="flat",
                  activebackground="#3a3f46").grid(row=0, column=1, padx=6)

    def _confirm_payment(self, win: tk.Toplevel):
        self.payment_done = True
        self.start_btn.config(state="normal")
        self.pay_btn.config(state="disabled")
        self.log("Zahlung bestätigt. Starten ist jetzt möglich.")
        try:
            win.destroy()
        except Exception:
            pass

    # ---------- UI-Log ----------
    def log(self, msg: str):
        self.status_label.config(text=msg)
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)
        self.update_idletasks()

    # ---------- Thread wrappers ----------
    def launch_instance_threaded(self):
        threading.Thread(target=self.launch_instance, daemon=True).start()

    def stop_instance_threaded(self):
        threading.Thread(target=self.stop_instance, daemon=True).start()

    def check_status_threaded(self):
        threading.Thread(target=self.check_status, daemon=True).start()

    # ---------- Actions ----------
    def launch_instance(self):
        try:
            if not self.payment_done:
                messagebox.showerror("Zahlung fehlt", "Bitte zuerst bezahlen.")
                return

            repo_url = self.repo_var.get().strip()
            if not (repo_url.startswith("https://github.com/") and repo_url.endswith(".git")):
                messagebox.showerror("Fehler",
                                     "Bitte eine gültige GitHub-URL im Format https://github.com/user/repo.git eingeben.")
                return

            # Nur eine Instanz gleichzeitig zulassen:
            if self.current_instance_id:
                st = api_status(self.current_instance_id)
                state = st.get("state")
                if state not in ("stopped", "shutting-down", "terminated"):
                    messagebox.showinfo("Info",
                        f"Es läuft bereits eine Instanz ({self.current_instance_id}, Status: {state}). "
                        f"Bitte diese zuerst stoppen.")
                    return

            self.log(f"Starte… Repo: {repo_url}")
            inst_id = api_start(repo_url, days=int(self.days_var.get() or 7), name="EC2App-Docker")
            self.current_instance_id = inst_id
            self.current_instance_ip = None
            self.log(f"Instance ID: {inst_id}")

            # Status pollen bis wir eine Public IP haben
            self.polling = True
            ip = None
            started_at = time.time()
            while self.polling and time.time() - started_at < OPEN_TIMEOUT_SECS:
                st = api_status(inst_id)
                state = (st.get("state") or "").lower()
                ip = st.get("public_ip")
                self.log(f"Status: {state} | Public IP: {ip or '-'}")
                if state == "running" and ip:
                    self.current_instance_ip = ip
                    break
                time.sleep(STATUS_POLL_SECS)

            # Wenn IP da: auf Port 5000 warten
            if self.current_instance_ip:
                self.log(f"Warte auf TCP-Port {APP_PORT}…")
                ok = False
                started = time.time()
                while time.time() - started < OPEN_TIMEOUT_SECS:
                    if can_connect(self.current_instance_ip, APP_PORT, timeout=2):
                        ok = True
                        break
                    time.sleep(2)

                base = f"http://{self.current_instance_ip}:{APP_PORT}"
                if ok:
                    # kurze Wartezeit, bis HTTP bereit ist
                    for _ in range(6):
                        try:
                            requests.get(base, timeout=2)
                            break
                        except Exception:
                            time.sleep(1)
                    self.log(f"Bereit → {base}")
                    webbrowser.open(base)
                else:
                    messagebox.showwarning("Hinweis",
                                           f"Instanz läuft, aber Port {APP_PORT} ist (noch) nicht erreichbar.\nURL: {base}")
                    self.log(f"Port {APP_PORT} nicht erreichbar. URL: {base}")
            else:
                self.log("Keine Public IP erhalten. Bitte Status prüfen.")

        except requests.HTTPError as e:
            try:
                data = e.response.json()
            except Exception:
                data = e.response.text
            messagebox.showerror("Fehler beim Start", f"{e}\n{data}")
            self.log(f"Fehler beim Start: {e} | {data}")
        except Exception as e:
            messagebox.showerror("Fehler beim Start", str(e))
            self.log(f"Fehler beim Start: {e}")

    def stop_instance(self):
        try:
            if not self.current_instance_id:
                self.log("Keine Instanz-ID vorhanden.")
                return
            api_stop(self.current_instance_id)
            self.log(f"Stop gesendet für {self.current_instance_id}")
        except requests.HTTPError as e:
            try:
                data = e.response.json()
            except Exception:
                data = e.response.text
            messagebox.showerror("Fehler beim Stoppen", f"{e}\n{data}")
            self.log(f"Stop-Fehler: {e} | {data}")
        except Exception as e:
            messagebox.showerror("Fehler beim Stoppen", str(e))
            self.log(f"Stop-Fehler: {e}")

    def check_status(self):
        try:
            if not self.current_instance_id:
                self.log("Keine Instanz-ID gesetzt.")
                return
            st = api_status(self.current_instance_id)
            state = st.get("state")
            ip = st.get("public_ip")
            self.current_instance_ip = ip or self.current_instance_ip
            self.log(f"Status: {state} | IP: {ip}")
        except requests.HTTPError as e:
            try:
                data = e.response.json()
            except Exception:
                data = e.response.text
            messagebox.showerror("Fehler beim Status", f"{e}\n{data}")
            self.log(f"Status-Fehler: {e} | {data}")
        except Exception as e:
            messagebox.showerror("Fehler beim Status", str(e))
            self.log(f"Status-Fehler: {e}")


if __name__ == "__main__":
    app = EC2AppLauncher()
    app.mainloop()



