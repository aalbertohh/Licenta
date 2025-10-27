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

stop_processing = False  # Global flag to stop processing early
BATCH_SIZE = 200         # Number of lines to process before GUI update
LOG_UPDATE_INTERVAL = 2000  # ms interval to refresh logs tab

# Escalating unforced-error penalty for consecutive errors.
def penalty_unforced_error(count):
    if count == 1:
        return -0.25
    elif count == 2:
        return -1.00
    elif count == 3:
        return -1.75
    else:
        return -2.00

ALPHA0, ALPHA1, ALPHA2, ALPHA3 = (0.50, 0.30, 0.13, 0.07)

class PSYScorerGUI:
    def __init__(self, master):
        self.master = master
        self.master.title("PSY Scorer with Code Logic")

        # -- Notebook with 3 tabs --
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

        # For storing matches
        self.matches = []  # Each match => {'match_name': ..., 'events': [...]}
                          # 'events' => list of (code, incA, incB, cumA, cumB, pointIndexA, pointIndexB, etc.)
        self.current_match_index = -1   # If you want to keep track of the currently displayed match

        # Start log auto-update
        self.master.after(LOG_UPDATE_INTERVAL, self.update_logs_periodically)

    # ---------------------------
    # Creating the GUI TABS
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

        # Progress Bar
        progress_frame = ttk.Frame(frame)
        progress_frame.pack(pady=5, fill='x')
        self.progress_label = ttk.Label(progress_frame, text="Idle")
        self.progress_label.pack(side='left', padx=5)
        self.progress_bar = ttk.Progressbar(progress_frame, orient='horizontal', length=300, mode='determinate')
        self.progress_bar.pack(side='left', padx=5)

        # Data Table: columns => match name, code, incA, incB, cumPSY_A, cumPSY_B
        columns = ("Match", "Code", "PSY_A", "PSY_B", "CumPSY_A", "CumPSY_B")
        self.tree = ttk.Treeview(frame, columns=columns, show="headings")
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=120, anchor="center")
        self.tree.pack(fill="both", expand=True)

        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=scrollbar.set)
        scrollbar.pack(side='right', fill='y')

    def create_stats_tab(self):
        self.stats_frame = ttk.Frame(self.tab_stats)
        self.stats_frame.pack(fill='both', expand=True)

        top_frame = ttk.Frame(self.stats_frame)
        top_frame.pack(side='top', fill='x', pady=5)

        # Combobox to select which match to display
        self.match_selector = ttk.Combobox(top_frame, state='readonly')
        self.match_selector.pack(side='left', padx=5)
        self.match_selector.bind("<<ComboboxSelected>>", self.on_match_selected)

        refresh_button = ttk.Button(top_frame, text="Refresh Chart", command=self.refresh_chart)
        refresh_button.pack(side='left', padx=5)

        # Matplotlib figure
        self.fig, self.ax = plt.subplots(figsize=(8,5), dpi=100)
        self.ax.set_title("PSY Evolution vs Points")
        self.ax.set_xlabel("Point Index")
        self.ax.set_ylabel("Cumulative PSY Value")

        self.canvas = FigureCanvasTkAgg(self.fig, self.stats_frame)
        self.canvas_widget = self.canvas.get_tk_widget()
        self.canvas_widget.pack(fill='both', expand=True)

        # Navigation toolbar
        self.toolbar = NavigationToolbar2Tk(self.canvas, self.stats_frame)
        self.toolbar.update()
        self.toolbar.pack(side='bottom', fill='x')

    def create_logs_tab(self):
        self.logs_frame = ttk.Frame(self.tab_logs)
        self.logs_frame.pack(fill='both', expand=True)

        self.log_text = tk.Text(self.logs_frame, wrap='word', height=20)
        self.log_text.pack(side='left', fill='both', expand=True)
        log_scrollbar = ttk.Scrollbar(self.logs_frame, orient='vertical', command=self.log_text.yview)
        self.log_text.configure(yscroll=log_scrollbar.set)
        log_scrollbar.pack(side='right', fill='y')

        self.copy_logs_button = ttk.Button(self.tab_logs, text="Copy Logs", command=self.copy_logs)
        self.copy_logs_button.pack(pady=5, side='bottom')

    # ---------------------------
    # Buttons on the Data Tab
    # ---------------------------
    def load_and_process_file(self):
        input_file = filedialog.askopenfilename(filetypes=[("Text/CSV Files","*.csv *.txt")])
        if not input_file:
            return

        # Clear old data
        self.tree.delete(*self.tree.get_children())
        self.matches.clear()
        self.progress_label.config(text="Processing...")

        threading.Thread(target=self.process_file, args=(input_file,), daemon=True).start()

    def stop_processing_btn(self):
        global stop_processing
        stop_processing = True
        logging.info("User requested to stop processing.")

    # ---------------------------
    # Code Processing
    # ---------------------------
    def process_file(self, input_file):
        global stop_processing
        stop_processing = False

        # Count lines first
        total_lines = 0
        with open(input_file, 'r', encoding='utf-8') as f:
            for _ in f:
                total_lines += 1

        self.progress_bar['value'] = 0
        self.progress_bar['maximum'] = total_lines

        line_count = 0
        current_match = None

        # Per-match data
        sumA = 0.0
        sumB = 0.0
        consec_err_A = 0
        consec_err_B = 0
        point_index = 0

        # Temporary storage for the current match’s events
        current_events = []  # list of (code, incA, incB, sumA, sumB, point_idx)

        def finalize_current_match(match_name, events):
            """
            Called whenever we encounter an empty line or the file ends,
            to store the match data permanently, and reset for next match.
            """
            if not match_name and not events:
                return
            self.matches.append({
                'match_name': match_name if match_name else f"Match {len(self.matches)+1}",
                'events': events[:]  # copy
            })

        with open(input_file, 'r', encoding='utf-8') as infile:
            for line in infile:
                if stop_processing:
                    logging.info("Stopping early due to user request.")
                    break

                line_count += 1
                text = line.strip()
                if not text:
                    # Empty line => finalize current match
                    finalize_current_match(current_match, current_events)
                    # Reset for next match
                    current_match = None
                    current_events = []
                    sumA = sumB = 0.0
                    consec_err_A = consec_err_B = 0
                    point_index = 0
                    continue

                if " vs " in text and ":" in text:
                    # New match header
                    # If we had an ongoing match, finalize it
                    finalize_current_match(current_match, current_events)
                    # Start new match
                    current_match = text
                    current_events = []
                    sumA = 0.0
                    sumB = 0.0
                    consec_err_A = 0
                    consec_err_B = 0
                    point_index = 0
                else:
                    # It's a code line: A1, A2, B3, etc.
                    code = text.strip().upper()
                    incA, incB = self.code_to_increments(code, consec_err_A, consec_err_B)
                    # Update consecutive error counters if it's an unforced error
                    if code.startswith('A3'):
                        consec_err_A += 1
                        consec_err_B = 0
                    elif code.startswith('B3'):
                        consec_err_B += 1
                        consec_err_A = 0
                    else:
                        # If not an unforced error, reset
                        if code.startswith('A'):
                            consec_err_A = 0
                        if code.startswith('B'):
                            consec_err_B = 0

                    sumA += incA
                    sumB += incB
                    point_index += 1
                    # Store event
                    current_events.append((code, incA, incB, sumA, sumB, point_index))

                # Update progress occasionally
                if line_count % BATCH_SIZE == 0:
                    self.progress_bar['value'] = line_count
                    self.progress_label.config(text=f"Processing... {line_count}/{total_lines}")
                    self.master.update_idletasks()

        # End of file => finalize last match
        finalize_current_match(current_match, current_events)

        # Now we have self.matches: a list of matches, each has events
        # Insert them into the TreeView
        self.insert_matches_into_tree()
        self.progress_bar['value'] = line_count
        self.progress_label.config(text="Done")
        logging.info(f"Finished reading {line_count} lines. Found {len(self.matches)} matches.")
        # Update the match selector
        match_names = [m['match_name'] for m in self.matches]
        self.match_selector['values'] = match_names
        if match_names:
            self.match_selector.current(0)
            self.on_match_selected()

    def code_to_increments(self, code, cErrA, cErrB):
        """
        Convert code => (incA, incB) given consecutive error counters.
        Examples:
          A1 => A +2.0, B -0.3
          A2 => A +1.0, B -0.2
          A3 => A => penalty, B +0.1
          B1 => B +2.0, A -0.3
          B2 => B +1.0, A -0.2
          B3 => B penalty, A +0.1
        """
        incA = 0.0
        incB = 0.0
        code = code.replace(" ", "")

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
                # consecutive penalty for A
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

    def insert_matches_into_tree(self):
        """
        Insert all matches' data into the TreeView:
          For each match: Insert a row with the match_name,
            then insert each code line.
        """
        self.tree.delete(*self.tree.get_children())
        for match in self.matches:
            # Insert match header row
            match_name = match['match_name']
            self.tree.insert("", "end", values=(match_name, "", "", "", "", ""))

            for evt in match['events']:
                # evt = (code, incA, incB, sumA, sumB, pointIndex)
                code, incA, incB, sumA, sumB, pointIndex = evt
                row_data = (
                    match_name,         # Match
                    code,               # Code
                    f"{incA:+.2f}",     # PSY_A
                    f"{incB:+.2f}",     # PSY_B
                    f"{sumA:+.2f}",     # CumPSY_A
                    f"{sumB:+.2f}"      # CumPSY_B
                )
                self.tree.insert("", "end", values=row_data)

    # ---------------------------
    # Graph Logic
    # ---------------------------
    def on_match_selected(self, event=None):
        """
        Called when user selects a match from the combobox.
        We refresh the chart for that match.
        """
        match_name = self.match_selector.get()
        if not match_name:
            return
        # find the match in self.matches
        for m in self.matches:
            if m['match_name'] == match_name:
                self.plot_match_graph(m)
                break

    def plot_match_graph(self, match_data):
        """
        Plot the evolution of PSY (and optionally a score) for this match.
        match_data: { 'match_name': str, 'events': [ (code,incA,incB,sumA,sumB,idx), ... ] }
        """
        events = match_data['events']
        x_vals = []
        a_vals = []
        b_vals = []

        for evt in events:
            code, incA, incB, sumA, sumB, pidx = evt
            # We'll use pidx as the X axis
            x_vals.append(pidx)
            a_vals.append(sumA)
            b_vals.append(sumB)

        self.ax.clear()
        self.ax.set_title(f"PSY Evolution for {match_data['match_name']}")
        self.ax.set_xlabel("Point Index")
        self.ax.set_ylabel("Cumulative PSY")

        self.ax.plot(x_vals, a_vals, marker='o', linestyle='-', color='blue', label='Player A PSY')
        self.ax.plot(x_vals, b_vals, marker='x', linestyle='--', color='red', label='Player B PSY')
        self.ax.legend()
        self.canvas.draw()

    def refresh_chart(self):
        """
        If you want a Refresh Chart button action. 
        It simply re-calls on_match_selected to re-draw.
        """
        self.on_match_selected()

    # ---------------------------
    # Save / Export Logic
    # ---------------------------
    def save_processed_data(self):
        """
        Save the entire processed data from self.matches to CSV.
        """
        out_file = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV Files","*.csv")])
        if not out_file:
            return
        try:
            with open(out_file, 'w', newline='', encoding='utf-8') as csvfile:
                writer = csv.writer(csvfile)
                writer.writerow(["Match","Code","PSY_A","PSY_B","CumPSY_A","CumPSY_B"])
                for m in self.matches:
                    match_name = m['match_name']
                    # Insert a header row or skip
                    writer.writerow([match_name,"","","","",""])
                    for evt in m['events']:
                        code, incA, incB, sumA, sumB, pidx = evt
                        writer.writerow([
                            match_name,
                            code,
                            f"{incA:+.2f}",
                            f"{incB:+.2f}",
                            f"{sumA:+.2f}",
                            f"{sumB:+.2f}",
                        ])
            messagebox.showinfo("Success", f"Data saved to {out_file}")
        except Exception as e:
            logging.error(f"Failed to save processed data: {e}")
            messagebox.showerror("Error", f"Could not save file: {e}")

    def save_psy_data(self):
        """
        Save only the PSY increments and sums, ignoring match headers.
        """
        out_file = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV Files","*.csv")])
        if not out_file:
            return
        try:
            with open(out_file, 'w', newline='', encoding='utf-8') as csvfile:
                writer = csv.writer(csvfile)
                writer.writerow(["incA","incB","cumPSY_A","cumPSY_B"])
                for m in self.matches:
                    for evt in m['events']:
                        code, incA, incB, sumA, sumB, pidx = evt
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
        self.update_logs()
        self.master.after(LOG_UPDATE_INTERVAL, self.update_logs_periodically)

    def update_logs(self):
        if os.path.exists('psy_debug.log'):
            with open('psy_debug.log','r',encoding='utf-8') as lf:
                self.log_text.delete(1.0, tk.END)
                self.log_text.insert(tk.END, lf.read())

    def copy_logs(self):
        logs = self.log_text.get(1.0, tk.END)
        self.master.clipboard_clear()
        self.master.clipboard_append(logs)
        messagebox.showinfo("Info","Logs copied to clipboard.")

if __name__ == "__main__":
    root = tk.Tk()
    app = PSYScorerGUI(root)
    root.mainloop()
