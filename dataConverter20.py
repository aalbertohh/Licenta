import csv
import os
from difflib import get_close_matches

def parse_raw_data(input_file):
    # Initialize a dictionary to store processed data for each match
    processed_data = {}
    current_match = None
    player_a = None
    player_b = None
    player_map = {}  # Map to track which player is A and which is B
    # Open the input CSV file
    with open(input_file, newline='', encoding='utf-8') as csvfile:
        reader = csv.reader(csvfile)
        next(reader)  # Skip the header line
        # Iterate over each row in the CSV file
        for row in reader:
            # Check if the row contains match header information
            if len(row) == 1:
                current_match = row[0]
                processed_data[current_match] = []
                # Extract player names from the match header
                if " vs " in current_match:
                    players = current_match.split(" vs ")
                    player_a, player_b = players[0].split(":")[-1].strip(), players[1].strip()
                    player_map[player_a.lower()] = "A"
                    player_map[player_b.lower()] = "B"
                    processed_data[current_match].append(f"Player A: {player_a}, Player B: {player_b}\n")
            # Ensure there are enough values in the row to unpack
            elif len(row) >= 5:
                server, sets, games, points, action = row[:5]  # Extract data from the row
                # Parse the action and determine the processed representation
                if player_a and player_b:
                    processed_action = parse_action(action, server, player_map)
                    if processed_action and current_match:
                        processed_data[current_match].append(processed_action)  # Append the processed action if it's valid
    return processed_data

def parse_action(action, server, player_map):
    # Define rules for parsing actions according to the explanation
    server = server.strip().lower()  # Convert server name to lowercase and strip whitespace for comparison
    closest_match = get_close_matches(server, player_map.keys(), n=1, cutoff=0.8)  # Find the closest matching player name
    if not closest_match:
        return None  # If no close match is found, return None
    player_role = player_map[closest_match[0]]
    # If the action is a winner or ace, assign "A1" or "B1" based on the server
    if action.lower() == "winner" or action.lower() == "ace":
        return f"{player_role}1"
    # If the action is a forced error, assign "B2" if player A commits it, or "A2" if player B commits it
    elif action.lower() == "forced error":
        return "B2" if player_role == "A" else "A2"
    # If the action is an unforced error or double fault, assign "A3" or "B3" based on the server
    elif action.lower() == "unforced error" or action.lower() == "double fault":
        return f"{player_role}3"
    # Return None if the action doesn't match any known type
    return None

def write_processed_data(output_file, processed_data):
    # Write the processed data to the output file
    with open(output_file, 'w', encoding='utf-8') as file:
        for match, actions in processed_data.items():
            file.write(f"{match}\n")  # Write the match header
            for action in actions:
                file.write(f"{action}\n")  # Write each processed action on a new line
            file.write("\n")  # Add a blank line between matches

def main():
    # Define the input and output file names
    input_file = r'C:\Users\Varu\OneDrive - Universitatea de Medicină, Farmacie, Științe și Tehnologie George Emil Palade din Târgu Mureș\Desktop\Licenta\Licenta\Tenis Data\tenisData - 303k.csv'
    output_file = 'processed_match_data.txt'

    # Check if the input file exists
    if not os.path.exists(input_file):
        print(f"Error: The file '{input_file}' does not exist.")
        return

    # Parse the raw data from the input file
    processed_data = parse_raw_data(input_file)
    # Write the processed data to the output file
    write_processed_data(output_file, processed_data)
    print(f"Processed data written to {output_file}")

if __name__ == "__main__":
    main()

    