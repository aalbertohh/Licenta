import csv
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import logging
import os

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

logging.basicConfig(
    level=logging.INFO,
    filename='psy_debug.log',
    filemode='w',
    format='%(asctime)s - %(levelname)s - %(message)s'
)

stop_processing = False   # Global flag to stop processing
BATCH_SIZE = 200          # Number of lines to process before GUI update
LOG_UPDATE_INTERVAL = 2000  # ms interval to refresh logs tab

def penalty_unforced_error(count):
    """
    Escalating unforced-error penalty for consecutive errors:
      1st => -0.25
      2nd => -1.00
      3rd => -1.75
      4th+ => -2.00
    """
    if count == 1:
        return -0.25
    elif count == 2:
        return -1.00
    elif count == 3:
        return -1.75
    else:
        return -2.00

class PSYScorerGUI:
    def __init__(self, master):
        self.master = master
        self.master.title("PSY Scorer with Code Logic + Score Lines")

        # If user closes the window, on_closing is called
        self.master.protocol("WM_DELETE_WINDOW", self.on_closing)

        # Notebook with three tabs
        self.notebook = ttk.Notebook(master)
        self.notebook.pack(fill='both', expand=True)

        self.tab_data = ttk.Frame(self.notebook)
        self.tab_stats = ttk.Frame(self.notebook)
        self.tab_logs = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_data, text='Data Processing')
        self.notebook.add(self.tab_stats, text='Statistics / Graph')
        self.notebook.add(self.tab_logs, text='Logs')

        self.create_data_tab()
        self.create_stats_tab()
        self.create_logs_tab()

        # Store multiple matches
        # Each match => {
        #   'match_name': str,
        #   'events': [
        #     (code, incA, incB, sumA, sumB, scoreA, scoreB, pointIndex)
        #   ]
        # }
        self.matches = []

        # We'll store the after() callback ID here so we can cancel it
        self.log_update_id = None
        # Schedule the logs update
        self.log_update_id = self.master.after(LOG_UPDATE_INTERVAL, self.update_logs_periodically)

    def on_closing(self):
        """
        Cleanup before the window is destroyed:
         - Cancel further callbacks
         - Stop processing if needed
        """
        global stop_processing
        stop_processing = True

        if self.log_update_id is not None:
            self.master.after_cancel(self.log_update_id)
            self.log_update_id = None

        # Now destroy the window
        self.master.destroy()

    # ---------------------------
    # Create the Data Tab
    # ---------------------------
    def create_data_tab(self):
        frame = ttk.Frame(self.tab_data)
        frame.pack(fill='both', expand=True)

        button_frame = ttk.Frame(frame)
        button_frame.pack(side='top', fill='x', pady=5)

        self.load_button = ttk.Button(button_frame, text="Load & Process File", command=self.load_and_process_file)
        self.load_button.pack(side='left', padx=5)

        self.stop_button = ttk.Button(button_frame, text="Stop", command=self.stop_processing_btn)
        self.stop_button.pack(side='left', padx=5)

        self.save_processed_button = ttk.Button(button_frame, text="Save Processed Data", command=self.save_processed_data)
        self.save_processed_button.pack(side='left', padx=5)

        self.save_psy_button = ttk.Button(button_frame, text="Save PSY Values Only", command=self.save_psy_data)
        self.save_psy_button.pack(side='left', padx=5)

        # Progress bar
        progress_frame = ttk.Frame(frame)
        progress_frame.pack(pady=5, fill='x')
        self.progress_label = ttk.Label(progress_frame, text="Idle")
        self.progress_label.pack(side='left', padx=5)
        self.progress_bar = ttk.Progressbar(progress_frame, orient='horizontal', length=300, mode='determinate')
        self.progress_bar.pack(side='left', padx=5)

        # Data Table
        columns = ("Match", "Code", "PSY_A", "PSY_B", "CumPSY_A", "CumPSY_B")
        self.tree = ttk.Treeview(frame, columns=columns, show="headings")
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=100, anchor="center")
        self.tree.pack(fill="both", expand=True)

        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=scrollbar.set)
        scrollbar.pack(side='right', fill='y')

    # ---------------------------
    # Create the Stats Tab
    # ---------------------------
    def create_stats_tab(self):
        self.stats_frame = ttk.Frame(self.tab_stats)
        self.stats_frame.pack(fill='both', expand=True)

        # Top panel with match selector & checkboxes
        top_panel = ttk.Frame(self.stats_frame)
        top_panel.pack(side='top', fill='x', pady=5)

        self.match_selector = ttk.Combobox(top_panel, state='readonly')
        self.match_selector.pack(side='left', padx=5)
        self.match_selector.bind("<<ComboboxSelected>>", self.on_match_selected)

        # Checkboxes to toggle score lines
        self.show_scoreA_var = tk.BooleanVar(value=True)
        self.show_scoreB_var = tk.BooleanVar(value=True)
        scoreA_check = ttk.Checkbutton(top_panel, text="Show Score A", variable=self.show_scoreA_var, command=self.refresh_chart)
        scoreA_check.pack(side='left', padx=5)
        scoreB_check = ttk.Checkbutton(top_panel, text="Show Score B", variable=self.show_scoreB_var, command=self.refresh_chart)
        scoreB_check.pack(side='left', padx=5)

        refresh_button = ttk.Button(top_panel, text="Refresh Chart", command=self.refresh_chart)
        refresh_button.pack(side='left', padx=5)

        # Matplotlib figure
        self.fig, self.axPSY = plt.subplots(figsize=(8,5), dpi=100)
        self.axPSY.set_title("PSY & Score vs Point Index")
        self.axPSY.set_xlabel("Point Index")
        self.axPSY.set_ylabel("Cumulative PSY / Score")

        self.canvas = FigureCanvasTkAgg(self.fig, self.stats_frame)
        self.canvas_widget = self.canvas.get_tk_widget()
        self.canvas_widget.pack(fill='both', expand=True)

        # Navigation Toolbar
        self.toolbar = NavigationToolbar2Tk(self.canvas, self.stats_frame)
        self.toolbar.update()
        self.toolbar.pack(side='bottom', fill='x')

    # ---------------------------
    # Create the Logs Tab
    # ---------------------------
    def create_logs_tab(self):
        logs_frame = ttk.Frame(self.tab_logs)
        logs_frame.pack(fill='both', expand=True)

        self.log_text = tk.Text(logs_frame, wrap='word', height=20)
        self.log_text.pack(side='left', fill='both', expand=True)

        log_scrollbar = ttk.Scrollbar(logs_frame, orient='vertical', command=self.log_text.yview)
        self.log_text.configure(yscroll=log_scrollbar.set)
        log_scrollbar.pack(side='right', fill='y')

        copy_logs_button = ttk.Button(logs_frame, text="Copy Logs", command=self.copy_logs)
        copy_logs_button.pack(pady=5, side='bottom')

    # ---------------------------
    # Buttons & Handlers
    # ---------------------------
    def load_and_process_file(self):
        file_path = filedialog.askopenfilename(
            filetypes=[
                ("All Files","*.*"),
                ("Text Files","*.txt"),
                ("CSV Files","*.csv")
            ]
        )
        if not file_path:
            return

        # Clear old data
        self.tree.delete(*self.tree.get_children())
        self.matches.clear()
        self.progress_label.config(text="Processing...")

        threading.Thread(target=self.process_file, args=(file_path,), daemon=True).start()

    def stop_processing_btn(self):
        global stop_processing
        stop_processing = True
        logging.info("User requested to stop processing.")

    # ---------------------------
    # File Processing
    # ---------------------------
    def process_file(self, file_path):
        global stop_processing
        stop_processing = False

        # Count lines
        total_lines = 0
        with open(file_path, 'r', encoding='utf-8') as f:
            for _ in f:
                total_lines += 1

        self.progress_bar['value'] = 0
        self.progress_bar['maximum'] = total_lines

        line_count = 0
        current_match_name = None

        sumA, sumB = 0.0, 0.0
        cErrA, cErrB = 0, 0
        scoreA, scoreB = 0, 0
        point_idx = 0
        current_events = []

        def finalize_match(name, evts):
            if not name and not evts:
                return
            self.matches.append({
                'match_name': name if name else f"Match {len(self.matches)+1}",
                'events': evts[:]
            })

        with open(file_path, 'r', encoding='utf-8') as infile:
            for line in infile:
                if stop_processing:
                    logging.info("Stopping early due to user request.")
                    break

                line_count += 1
                text = line.strip()

                if not text:
                    # Empty line => finalize match
                    finalize_match(current_match_name, current_events)
                    current_match_name = None
                    current_events = []
                    sumA = sumB = 0.0
                    cErrA = cErrB = 0
                    scoreA = scoreB = 0
                    point_idx = 0
                    continue

                if " vs " in text and ":" in text:
                    # New match header
                    finalize_match(current_match_name, current_events)
                    current_match_name = text
                    current_events = []
                    sumA = sumB = 0.0
                    cErrA = cErrB = 0
                    scoreA = scoreB = 0
                    point_idx = 0
                else:
                    # Code line
                    code = text.upper()
                    incA, incB = self.code_to_increments(code, cErrA, cErrB)

                    # Check unforced error logic
                    winner = self.get_winner_from_code(code)
                    if code.startswith('A3'):
                        cErrA += 1
                        cErrB = 0
                    elif code.startswith('B3'):
                        cErrB += 1
                        cErrA = 0
                    else:
                        # Not an unforced error => reset consecutive counters for that hitter
                        if code.startswith('A'):
                            cErrA = 0
                        if code.startswith('B'):
                            cErrB = 0

                    sumA += incA
                    sumB += incB

                    # Score
                    if winner == 'A':
                        scoreA += 1
                    elif winner == 'B':
                        scoreB += 1

                    point_idx += 1
                    current_events.append((
                        code,
                        incA, incB,
                        sumA, sumB,
                        scoreA, scoreB,
                        point_idx
                    ))

                if line_count % BATCH_SIZE == 0:
                    self.progress_bar['value'] = line_count
                    self.progress_label.config(text=f"Processing... {line_count}/{total_lines}")
                    if self.master and self.master.winfo_exists():
                        self.master.update_idletasks()

        # finalize last match
        finalize_match(current_match_name, current_events)

        self.progress_bar['value'] = line_count
        self.progress_label.config(text="Done")

        self.insert_matches_into_tree()
        # Populate combobox
        match_list = [m['match_name'] for m in self.matches if m['match_name']]
        self.match_selector['values'] = match_list
        if match_list:
            self.match_selector.current(0)
            self.on_match_selected()

        logging.info(f"Finished reading {line_count} lines. Found {len(self.matches)} matches.")

    def code_to_increments(self, code, cErrA, cErrB):
        code = code.replace(" ","")
        incA, incB = 0.0, 0.0
        if len(code) < 2:
            return (0.0, 0.0)

        player = code[0]
        ctype  = code[1]

        if player == 'A':
            if ctype == '1':
                incA = 2.0
                incB = -0.3
            elif ctype == '2':
                incA = 1.0
                incB = -0.2
            elif ctype == '3':
                incA = penalty_unforced_error(cErrA+1)
                incB = 0.1
        elif player == 'B':
            if ctype == '1':
                incB = 2.0
                incA = -0.3
            elif ctype == '2':
                incB = 1.0
                incA = -0.2
            elif ctype == '3':
                incB = penalty_unforced_error(cErrB+1)
                incA = 0.1

        return (incA, incB)

    def get_winner_from_code(self, code):
        """
        Return 'A' or 'B' depending on who won the point:
         A1, A2 => A
         A3 => B
         B1, B2 => B
         B3 => A
        """
        code = code.replace(" ", "")
        if code.startswith('A'):
            if code == 'A3':
                return 'B'
            else:
                return 'A'
        elif code.startswith('B'):
            if code == 'B3':
                return 'A'
            else:
                return 'B'
        return None

    def insert_matches_into_tree(self):
        """ Insert into the TreeView (PSY columns only, no score columns). """
        self.tree.delete(*self.tree.get_children())
        for match in self.matches:
            mname = match['match_name']
            self.tree.insert("", "end", values=(mname, "", "", "", "", ""))  # header row

            for evt in match['events']:
                code = evt[0]
                incA, incB = evt[1], evt[2]
                sumA, sumB = evt[3], evt[4]
                # We skip the score columns in the table
                row_data = (
                    mname,
                    code,
                    f"{incA:+.2f}",
                    f"{incB:+.2f}",
                    f"{sumA:+.2f}",
                    f"{sumB:+.2f}"
                )
                self.tree.insert("", "end", values=row_data)

    # ---------------------------
    # Graphing
    # ---------------------------
    def on_match_selected(self, event=None):
        match_name = self.match_selector.get()
        if not match_name:
            return
        # find the match
        for m in self.matches:
            if m['match_name'] == match_name:
                self.plot_match(m)
                break

    def plot_match(self, match_data):
        """
        Plot PSY lines for A & B, plus optional score lines for A & B, in the same axis.
        """
        self.axPSY.clear()
        self.axPSY.set_title(f"PSY & Score vs. Point Index\n{match_data['match_name']}")
        self.axPSY.set_xlabel("Point Index")
        self.axPSY.set_ylabel("Cumulative PSY / Score")

        events = match_data['events']
        x_vals = []
        psyA_vals, psyB_vals = [], []
        scoreA_vals, scoreB_vals = [], []

        for evt in events:
            code, incA, incB, sumA, sumB, scA, scB, pidx = evt
            x_vals.append(pidx)
            psyA_vals.append(sumA)
            psyB_vals.append(sumB)
            scoreA_vals.append(scA)
            scoreB_vals.append(scB)

        # Plot PSY lines
        self.axPSY.plot(x_vals, psyA_vals, color='blue', linestyle='-', marker='o', label='PSY A')
        self.axPSY.plot(x_vals, psyB_vals, color='red', linestyle='--', marker='x', label='PSY B')

        # Plot Score lines (togglable)
        if self.show_scoreA_var.get():
            self.axPSY.plot(x_vals, scoreA_vals, color='green', linestyle='-', marker='^', label='Score A')
        if self.show_scoreB_var.get():
            self.axPSY.plot(x_vals, scoreB_vals, color='orange', linestyle='--', marker='v', label='Score B')

        self.axPSY.legend()
        self.canvas.draw()

    def refresh_chart(self):
        self.on_match_selected()

    # ---------------------------
    # Save / Export
    # ---------------------------
    def save_processed_data(self):
        out_file = filedialog.asksaveasfilename(
            defaultextension=".csv", 
            filetypes=[("CSV Files","*.csv"), ("All Files","*.*")]
        )
        if not out_file:
            return
        try:
            with open(out_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(["Match","Code","incA","incB","cumPSY_A","cumPSY_B","scoreA","scoreB"])
                for m in self.matches:
                    mname = m['match_name']
                    # header row for each match
                    writer.writerow([mname,"","","","","","",""])
                    for evt in m['events']:
                        code, incA, incB, sumA, sumB, scA, scB, idx = evt
                        writer.writerow([
                            mname,
                            code,
                            f"{incA:+.2f}",
                            f"{incB:+.2f}",
                            f"{sumA:+.2f}",
                            f"{sumB:+.2f}",
                            scA,
                            scB
                        ])
            messagebox.showinfo("Success", f"Processed data saved to {out_file}")
        except Exception as e:
            logging.error(f"Failed to save data: {e}")
            messagebox.showerror("Error", f"Could not save file: {e}")

    def save_psy_data(self):
        out_file = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV Files","*.csv"), ("All Files","*.*")]
        )
        if not out_file:
            return
        try:
            with open(out_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(["incA","incB","cumPSY_A","cumPSY_B"])
                for m in self.matches:
                    for evt in m['events']:
                        code, incA, incB, sumA, sumB, scA, scB, idx = evt
                        writer.writerow([
                            f"{incA:+.2f}",
                            f"{incB:+.2f}",
                            f"{sumA:+.2f}",
                            f"{sumB:+.2f}"
                        ])
            messagebox.showinfo("Success", f"PSY data saved to {out_file}")
        except Exception as e:
            logging.error(f"Failed to save PSY data: {e}")
            messagebox.showerror("Error", f"Could not save file: {e}")

    # ---------------------------
    # Logs
    # ---------------------------
    def update_logs_periodically(self):
        # If window is gone, do nothing
        if not self.master or not self.master.winfo_exists():
            return

        self.update_logs()
        self.log_update_id = self.master.after(LOG_UPDATE_INTERVAL, self.update_logs_periodically)

    def update_logs(self):
        if os.path.exists('psy_debug.log'):
            with open('psy_debug.log','r',encoding='utf-8') as lf:
                text = lf.read()
                self.log_text.delete(1.0, tk.END)
                self.log_text.insert(tk.END, text)

    def copy_logs(self):
        logs = self.log_text.get(1.0, tk.END)
        self.master.clipboard_clear()
        self.master.clipboard_append(logs)
        messagebox.showinfo("Info","Logs copied to clipboard.")

if __name__ == "__main__":
    root = tk.Tk()
    app = PSYScorerGUI(root)
    root.mainloop()
