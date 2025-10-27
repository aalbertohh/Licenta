import pandas as pd

def initialize_players(match_data):
    """
    Initialize players based on the first rows of each match.
    """
    player_a = match_data['Server'].iloc[0]
    player_b = None
    
    # Search for the second player
    for i, row in match_data.iterrows():
        if row['Server'] != player_a:
            player_b = row['Server']
            break
    
    return {'A': player_a, 'B': player_b}

def transform_outcome(outcome):
    """
    Transform 'forced error' into 'forced unerror' and return the rest as is.
    """
    if outcome == 'forced error':
        return 'forced unerror'
    return outcome

def determine_point_winner(server, outcome, players):
    """
    Determine who won the point based on the server and the outcome.
    """
    if server == players['A']:
        if outcome in ['winner', 'ace']:
            return 'A1'
        elif outcome == 'forced unerror':
            return 'A2'
        elif outcome in ['unforced error', 'double fault']:
            return 'A3'
    elif server == players['B']:
        if outcome in ['winner', 'ace']:
            return 'B1'
        elif outcome == 'forced unerror':
            return 'B2'
        elif outcome in ['unforced error', 'double fault']:
            return 'B3'
    return None

def process_match_data(match_data):
    """
    Process match data and return the processed results with A1, A2, etc.
    """
    processed_data = []
    
    # Initialize players (A and B)
    players = initialize_players(match_data)
    
    # Process each point in the match
    for _, row in match_data.iterrows():
        server = row['Server']
        outcome = transform_outcome(row['Outcome'])
        result = determine_point_winner(server, outcome, players)
        
        if result:
            processed_data.append(result)
    
    return processed_data

def process_large_csv(file_path):
    """
    Process a large CSV file containing multiple matches and output the processed results.
    """
    # Specify the correct path to your CSV file
    file_path = 'C:\Users\Varu\OneDrive - Universitatea de Medicină, Farmacie, Științe și Tehnologie George Emil Palade din Târgu Mureș\Desktop\Licenta\tenisData - 153k lines.csv'

    # Read the CSV file into a Pandas DataFrame
    df = pd.read_csv(file_path)
    
    # Initialize an empty list to store all processed results
    final_results = []
    
    # Detect the beginning and end of each match based on the Match title
    current_match_name = None
    current_match_data = []
    
    for index, row in df.iterrows():
        match_name = row['Match']
        
        # Detect match change
        if match_name != current_match_name:
            # If there is an ongoing match, process it
            if current_match_data:
                print(f"Processing match: {current_match_name}")
                processed_match = process_match_data(pd.DataFrame(current_match_data))
                
                # Add match header and the processed match data
                final_results.append(f"Match: {current_match_name}")
                final_results.extend(processed_match)
            
            # Start a new match
            current_match_name = match_name
            current_match_data = []
        
        # Append current row to the ongoing match
        current_match_data.append(row)
    
    # Process the last match
    if current_match_data:
        print(f"Processing match: {current_match_name}")
        processed_match = process_match_data(pd.DataFrame(current_match_data))
        
        final_results.append(f"Match: {current_match_name}")
        final_results.extend(processed_match)
    
    # Write the results to a new output file
    with open("processed_results.txt", "w") as file:
        for line in final_results:
            file.write(f"{line}\n")
    
    print("Processing complete. Results saved to 'processed_results.txt'.")

# Exemplu de rulare:
file_path = '/mnt/data/tenisData - 153k lines.csv'
process_large_csv(file_path)
