import csv
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import logging
import os

logging.basicConfig(
    level=logging.DEBUG,
    filename='debug.log',
    filemode='w',
    format='%(asctime)s - %(levelname)s - %(message)s'
)

stop_processing = False  
BATCH_SIZE = 500         
LOG_UPDATE_INTERVAL = 2000  

def parse_tennis_score(score_str):
    score_str = score_str.replace('–', '-').replace('—', '-').replace('‑', '-')
    parts = score_str.split('-')
    if len(parts) != 2:
        logging.warning(f"Points format error: '{score_str}' does not split into two parts.")
        return (0,0)
    left, right = parts[0].strip(), parts[1].strip()

    def to_num(val):
        mapping = {'0':0, '15':1, '30':2, '40':3, 'AD':4}
        if val in mapping:
            return mapping[val]
        else:
            logging.warning(f"Unexpected score value: {val} in '{score_str}'")
            return 0

    return (to_num(left), to_num(right))

def identify_point_winner(prev_sets_a, prev_sets_b, prev_games_a, prev_games_b,
                          prev_pa, prev_pb,
                          cur_sets_a, cur_sets_b, cur_games_a, cur_games_b,
                          cur_pa, cur_pb):
    """
    Determine the winner based on sets/games/points transitions.
    If this returns None, we fallback to the event description in assign_code().
    """
    if (cur_games_a != prev_games_a or cur_games_b != prev_games_b):
        if cur_games_a == prev_games_a + 1:
            return 'A'
        elif cur_games_b == prev_games_b + 1:
            return 'B'

    if (cur_sets_a != prev_sets_a or cur_sets_b != prev_sets_b):
        if cur_sets_a == prev_sets_a + 1:
            return 'A'
        elif cur_sets_b == prev_sets_b + 1:
            return 'B'

    if cur_pa == prev_pa + 1 and cur_pb == prev_pb:
        return 'A'
    elif cur_pb == prev_pb + 1 and cur_pa == prev_pa:
        return 'B'

    logging.warning("Cannot determine point winner from sets/games/points transition.")
    return None

def fallback_winner_from_description(desc_lower, server_is_A):
    """
    If sets/games/points fail to identify the winner, deduce the winner from the description & server.
    - unforced error/double fault => server lost => winner is the *other* player
    - forced error/winner/ace => server is the winner
    """
    if 'unforced error' in desc_lower or 'double fault' in desc_lower:
        return 'B' if server_is_A else 'A'
    else:
        return 'A' if server_is_A else 'B'

def assign_code(winner, description, server_is_A):
    """
    Determine code (A 1, A 2, A 3, B 1, B 2, B 3) from winner & description.
    Re-order checks so "unforced error" is checked first, 
    ensuring it won't be mistaken for "forced error."
    """
    desc_lower = description.lower().strip()
    loser = 'B' if winner == 'A' else 'A'

    if 'unforced error' in desc_lower:
        return f"{loser} 3"

    if 'double fault' in desc_lower:
        actor = 'A' if server_is_A else 'B'
        return f"{actor} 3"

    if 'ace' in desc_lower:
        actor = 'A' if server_is_A else 'B'
        return f"{actor} 1"

    if 'winner' in desc_lower:
        return f"{winner} 1"

    if 'forced error' in desc_lower or 'force an error' in desc_lower:
        return f"{winner} 2"

    logging.warning(f"Unrecognized description: '{description}'. Defaulting to {winner} 1 code.")
    return f"{winner} 1"

def tennis_score_to_string(pa, pb):
    mapping_back = {0:'0', 1:'15', 2:'30', 3:'40', 4:'AD'}
    return f"{mapping_back.get(pa,'0')}‑{mapping_back.get(pb,'0')}"

def extract_players_from_header(current_match):
    if ' vs ' not in current_match:
        logging.warning(f"No 'vs' found in match header: {current_match}")
        return current_match.strip(), "Unknown Player B"

    parts = current_match.split(' vs ')
    player_b_name = parts[1].strip()
    left_part = parts[0]
    if ':' in left_part:
        player_a_name = left_part.split(':')[-1].strip()
    else:
        segments = left_part.split()
        if len(segments) > 0:
            player_a_name = " ".join(segments[-2:])
        else:
            player_a_name = left_part.strip()

    return player_a_name, player_b_name

def display_gui():
    root = tk.Tk()
    root.title("Tennis Match Data Processor")
    root.geometry("1200x800")

    notebook = ttk.Notebook(root)
    notebook.pack(fill='both', expand=True)

    tab_data = ttk.Frame(notebook)
    tab_stats = ttk.Frame(notebook)
    tab_logs = ttk.Frame(notebook)

    notebook.add(tab_data, text='Data Table')
    notebook.add(tab_stats, text='Statistics')
    notebook.add(tab_logs, text='Logs')

    # ---------------- Statistics Data ----------------
    stats_matches_count = 0
    stats_match_outcomes = {}
    stats_codes_count = { "A 1":0, "A 2":0, "A 3":0, "B 1":0, "B 2":0, "B 3":0 }
    status_counts = {"Match": 0, "Mismatch": 0}

    def finalize_match(sets_a, sets_b):
        outcome_str = f"{sets_a}-{sets_b}"
        stats_match_outcomes[outcome_str] = stats_match_outcomes.get(outcome_str, 0) + 1

    def update_statistics_tab():
        stats_text.delete(1.0, tk.END)
        stats_text.insert(tk.END, "=== STATISTICS ===\n\n")
        stats_text.insert(tk.END, f"Total Matches Processed: {stats_matches_count}\n\n")

        stats_text.insert(tk.END, "Match Outcomes (Sets Score):\n")
        for outcome, count in stats_match_outcomes.items():
            stats_text.insert(tk.END, f"  {outcome}: {count}\n")
        stats_text.insert(tk.END, "\n")

        stats_text.insert(tk.END, "Codes Distribution:\n")
        total_codes = sum(stats_codes_count.values())
        for code, count in stats_codes_count.items():
            perc = (count / total_codes * 100) if total_codes > 0 else 0
            stats_text.insert(tk.END, f"  {code}: {count} ({perc:.2f}%)\n")
        stats_text.insert(tk.END, "\n")

        stats_text.insert(tk.END, "Status Distribution:\n")
        total_status = sum(status_counts.values())
        for st, cnt in status_counts.items():
            perc = (cnt / total_status * 100) if total_status > 0 else 0
            stats_text.insert(tk.END, f"  {st}: {cnt} ({perc:.2f}%)\n")

    def load_and_process_file():
        input_file = filedialog.askopenfilename(filetypes=[("CSV files", "*.csv"), ("Text files","*.txt")])
        if input_file:
            start_processing(input_file)

    def load_default_file():
        input_file = r'C:\path\to\tenisDataDemo.csv'
        if os.path.exists(input_file):
            start_processing(input_file)
        else:
            messagebox.showerror("Error", f"File not found: {input_file}")

    def start_processing(input_file):
        global stop_processing
        stop_processing = False

        total_lines = 0
        try:
            with open(input_file, 'r', encoding='utf-8') as f:
                for _ in f:
                    total_lines += 1
        except Exception as e:
            messagebox.showerror("Error", f"Cannot read file: {e}")
            return

        progress_bar['value'] = 0
        progress_bar['maximum'] = total_lines
        progress_bar_label.config(text="Processing...")

        tree.delete(*tree.get_children())

        threading.Thread(target=process_file, args=(input_file, total_lines), daemon=True).start()

    def stop_processing_btn():
        global stop_processing
        stop_processing = True
        logging.info("User requested to stop processing.")

    def process_file(input_file, total_lines):
        global stop_processing
        nonlocal stats_matches_count

        player_a_name = None
        player_b_name = None
        prev_sets_a = prev_sets_b = 0
        prev_games_a = prev_games_b = 0
        prev_pa = prev_pb = 0
        have_previous_line = False
        current_match = None

        last_sets_a = 0
        last_sets_b = 0

        line_count = 0
        processed_batch = []

        try:
            with open(input_file, 'r', encoding='utf-8') as infile:
                reader = csv.reader(infile)
                for row in reader:
                    if stop_processing:
                        logging.info("Stopping early due to user request.")
                        break

                    line_count += 1
                    row = [r.strip() for r in row if r is not None]

                    if len(row) == 1 and ' vs ' in row[0]:
                        if current_match is not None:
                            finalize_match(last_sets_a, last_sets_b)

                        current_match = row[0]
                        processed_batch.append([f"--- New Match: {current_match} ---"] + [""]*9)
                        stats_matches_count += 1

                        player_a_name, player_b_name = extract_players_from_header(current_match)

                        prev_sets_a = prev_sets_b = 0
                        prev_games_a = prev_games_b = 0
                        prev_pa = prev_pb = 0
                        have_previous_line = False
                    elif len(row) >= 5:
                        server, sets_str, games_str, points_str, description = row[0:5]

                        def parse_pair(s):
                            s = s.replace('–','-').replace('—','-').replace('‑','-')
                            parts = s.split('-')
                            if len(parts) != 2:
                                logging.warning(f"Sets/Games format error: '{s}'")
                                return (0,0)
                            try:
                                left = int(parts[0])
                                right = int(parts[1])
                                return (left,right)
                            except ValueError:
                                logging.warning(f"Non-integer in sets/games: '{s}'")
                                return (0,0)

                        sets_a, sets_b = parse_pair(sets_str)
                        games_a, games_b = parse_pair(games_str)
                        cur_pa, cur_pb = parse_tennis_score(points_str)

                        server_is_A = (server == player_a_name)

                        if not have_previous_line:
                            prev_sets_a = prev_sets_b = 0
                            prev_games_a = prev_games_b = 0
                            prev_pa = 0
                            prev_pb = 0
                            have_previous_line = True

                        winner = identify_point_winner(
                            prev_sets_a, prev_sets_b,
                            prev_games_a, prev_games_b,
                            prev_pa, prev_pb,
                            sets_a, sets_b,
                            games_a, games_b,
                            cur_pa, cur_pb
                        )

                        if winner is None:
                            # If we can't find the winner from sets/games/points, 
                            # fallback to logic from the description & server
                            desc_lower = description.lower().strip()
                            fallback = fallback_winner_from_description(desc_lower, server_is_A)
                            logging.debug(f"Falling back to server-based logic => winner={fallback}")
                            winner = fallback

                        code = assign_code(winner, description, server_is_A)

                        if code in stats_codes_count:
                            stats_codes_count[code] += 1

                        calc_score = tennis_score_to_string(cur_pa, cur_pb)
                        status = "Match" if calc_score == points_str else "Mismatch"
                        status_counts[status] = status_counts.get(status, 0) + 1

                        processed_batch.append([
                            server, sets_str, games_str, points_str,
                            description, code, calc_score, points_str, status, ""
                        ])

                        prev_sets_a, prev_sets_b = sets_a, sets_b
                        prev_games_a, prev_games_b = games_a, games_b
                        prev_pa, prev_pb = cur_pa, cur_pb
                        last_sets_a, last_sets_b = sets_a, sets_b
                    else:
                        logging.warning(f"Skipping line with unexpected format: {row}")

                    if line_count % BATCH_SIZE == 0:
                        insert_rows_to_tree(processed_batch)
                        processed_batch.clear()
                        update_progress(line_count, total_lines)
                        root.update_idletasks()

                if current_match is not None and not stop_processing:
                    finalize_match(last_sets_a, last_sets_b)

            if processed_batch:
                insert_rows_to_tree(processed_batch)
                processed_batch.clear()

            update_statistics_tab()
            messagebox.showinfo("Info", f"Processed {line_count} lines. Stopped: {stop_processing}")
            progress_bar_label.config(text="Done")
            update_log_display()

        except Exception as e:
            logging.error(f"Failed to process file: {e}")
            messagebox.showerror("Error", f"Failed to process file: {e}")
            progress_bar_label.config(text="Error")
            update_log_display()

    def insert_rows_to_tree(rows):
        for row in rows:
            tree.insert("", "end", values=row)

    def update_progress(line_count, total_lines):
        progress_bar['value'] = line_count
        if line_count < total_lines:
            progress_bar_label.config(text=f"Processing... {line_count}/{total_lines}")
        else:
            progress_bar_label.config(text="Done")

    def save_file(tree_widget):
        output_file = filedialog.asksaveasfilename(defaultextension=".csv", 
                                                   filetypes=[("CSV files", "*.csv")])
        if output_file:
            try:
                with open(output_file, 'w', newline='', encoding='utf-8') as outfile:
                    writer = csv.writer(outfile)
                    writer.writerow([
                        "Server", "Sets", "Games", "Points", "Description", 
                        "Code", "Calculated Score", "Original Score", "Status", ""
                    ])
                    for row_id in tree_widget.get_children():
                        row_data = tree_widget.item(row_id)['values']
                        writer.writerow(row_data)
                messagebox.showinfo("Success", f"File saved successfully: {output_file}")
            except Exception as e:
                logging.error(f"Failed to save file: {e}")
                messagebox.showerror("Error", f"Failed to save file: {e}")

    def save_codes_file():
        output_file = filedialog.asksaveasfilename(defaultextension=".csv", 
                                                   filetypes=[("CSV files", "*.csv")])
        if output_file:
            try:
                with open(output_file, 'w', newline='', encoding='utf-8') as outfile:
                    writer = csv.writer(outfile)
                    writer.writerow(["Code"])
                    for row_id in tree.get_children():
                        row_vals = tree.item(row_id)['values']
                        if len(row_vals) >= 6:
                            code_val = row_vals[5]  
                            writer.writerow([code_val])
                messagebox.showinfo("Success", f"File with codes saved successfully: {output_file}")
            except Exception as e:
                logging.error(f"Failed to save codes file: {e}")
                messagebox.showerror("Error", f"Failed to save codes file: {e}")

    def copy_logs():
        logs = log_text.get(1.0, tk.END)
        root.clipboard_clear()
        root.clipboard_append(logs)
        messagebox.showinfo("Info", "Logs copied to clipboard")

    def update_log_display():
        if os.path.exists('debug.log'):
            with open('debug.log','r',encoding='utf-8') as lf:
                log_text.delete(1.0, tk.END)
                log_text.insert(tk.END, lf.read())

    def periodically_update_logs():
        update_log_display()
        root.after(LOG_UPDATE_INTERVAL, periodically_update_logs)

    # -- Layout (Data Tab) --
    button_frame = ttk.Frame(tab_data)
    button_frame.pack(pady=5, fill='x')

    load_button = ttk.Button(button_frame, text="Load and Process File", command=load_and_process_file)
    load_button.pack(side='left', padx=5)

    load_default_button = ttk.Button(button_frame, text="Load Default File", command=load_default_file)
    load_default_button.pack(side='left', padx=5)

    save_button_ = ttk.Button(button_frame, text="Save Processed Data", command=lambda: save_file(tree))
    save_button_.pack(side='left', padx=5)

    save_codes_button_ = ttk.Button(button_frame, text="Save Codes Only", command=save_codes_file)
    save_codes_button_.pack(side='left', padx=5)

    stop_button_ = ttk.Button(button_frame, text="Stop Processing", command=stop_processing_btn)
    stop_button_ .pack(side='left', padx=5)

    # Progress bar
    progress_frame = ttk.Frame(tab_data)
    progress_frame.pack(pady=10, fill='x')
    progress_bar_label = ttk.Label(progress_frame, text="Idle")
    progress_bar_label.pack(side='left', padx=5)

    progress_bar = ttk.Progressbar(progress_frame, orient='horizontal', length=800, mode='determinate')
    progress_bar.pack(side='left', padx=5)

    # Data table
    columns = ["Server", "Sets", "Games", "Points", "Description", 
               "Code", "Calculated Score", "Original Score", "Status", ""]
    tree = ttk.Treeview(tab_data, columns=columns, show="headings")
    for col in columns:
        tree.heading(col, text=col)
        tree.column(col, width=120, anchor="center")
    tree.pack(fill="both", expand=True)

    scrollbar = ttk.Scrollbar(tab_data, orient="vertical", command=tree.yview)
    tree.configure(yscroll=scrollbar.set)
    scrollbar.pack(side='right', fill='y')

    # -- Statistics Tab --
    stats_frame = ttk.Frame(tab_stats)
    stats_frame.pack(fill='both', expand=True)

    stats_text = tk.Text(stats_frame, wrap='word', height=20)
    stats_text.pack(side='left', fill='both', expand=True)
    stats_scrollbar = ttk.Scrollbar(stats_frame, orient='vertical', command=stats_text.yview)
    stats_text.configure(yscroll=stats_scrollbar.set)
    stats_scrollbar.pack(side='right', fill='y')

    # -- Logs Tab --
    logs_frame = ttk.Frame(tab_logs)
    logs_frame.pack(fill='both', expand=True)

    log_text = tk.Text(logs_frame, wrap='word', height=20)
    log_text.pack(side='left', fill='both', expand=True)
    log_scrollbar = ttk.Scrollbar(logs_frame, orient='vertical', command=log_text.yview)
    log_text.configure(yscroll=log_scrollbar.set)
    log_scrollbar.pack(side='right', fill='y')

    copy_logs_button = ttk.Button(tab_logs, text="Copy Logs", command=copy_logs)
    copy_logs_button.pack(pady=5)

    root.after(LOG_UPDATE_INTERVAL, periodically_update_logs)

    root.mainloop()


display_gui()
