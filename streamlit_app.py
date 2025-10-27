###############################################
# streamlit_app.py
###############################################
import streamlit as st
import numpy as np
import pandas as pd
import os
from sklearn.preprocessing import MinMaxScaler
import tensorflow as tf
from tensorflow.keras.models import load_model
import matplotlib.pyplot as plt

# We'll assume we have the same columns: 
# "Match","Code","PSY_A","PSY_B","CumPSY_A","CumPSY_B"
# and the same approach for shifting next-step. 
# For simplicity, let's replicate that logic 
# in a simpler or partial form here, so we can get 
# the match's sequence to predict.

@st.cache_data
def load_data(csv_path):
    """Loads the CSV data, removes separator rows, returns DataFrame."""
    df = pd.read_csv(csv_path, header=0)
    
    valid_codes = {'A1','A2','A3','B1','B2','B3'}
    df = df[df['Code'].isin(valid_codes)].copy()
    df.reset_index(drop=True, inplace=True)
    
    # Convert columns to numeric
    for col in ['PSY_A','PSY_B','CumPSY_A','CumPSY_B']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    df.dropna(subset=['PSY_A','PSY_B','CumPSY_A','CumPSY_B'], inplace=True)
    df.reset_index(drop=True, inplace=True)
    return df

@st.cache_data
def load_scaler_and_model():
    """Loads the saved model and returns the scaler info. 
       We'll assume we store label_scaler info if needed, 
       but here we might keep it simpler:
    """
    model = load_model("my_lstm_model.h5")
    # In this minimal example, we haven't explicitly saved 
    # the MinMaxScaler to disk. We'll re-create it 
    # the same way we did in ml_pipeline. 
    # Alternatively, we could pickle it in ml_pipeline.
    return model

def create_label_scaler(df_shifted):
    """Re-create the label scaler used in ml_pipeline by fitting on 
    the next-step columns. This must match the logic from ml_pipeline."""
    label_cols = ['PSY_A_next','PSY_B_next','CumPSY_A_next','CumPSY_B_next']
    scaler = MinMaxScaler()
    scaler.fit(df_shifted[label_cols])
    return scaler

def one_hot_encode(code):
    valid_codes = ['A1','A2','A3','B1','B2','B3']
    code_to_idx = {c: i for i, c in enumerate(valid_codes)}
    vec = [0]*6
    vec[code_to_idx[code]] = 1
    return vec

def get_shifted_df(df):
    """Similar to what we did in ml_pipeline, 
    group by match, shift -1 for next-step, drop last row."""
    all_data = []
    for m_id in df['Match'].unique():
        match_df = df[df['Match'] == m_id].copy()
        match_df.sort_index(inplace=True)
        match_df['PSY_A_next'] = match_df['PSY_A'].shift(-1)
        match_df['PSY_B_next'] = match_df['PSY_B'].shift(-1)
        match_df['CumPSY_A_next'] = match_df['CumPSY_A'].shift(-1)
        match_df['CumPSY_B_next'] = match_df['CumPSY_B'].shift(-1)
        match_df.dropna(subset=['PSY_A_next','PSY_B_next','CumPSY_A_next','CumPSY_B_next'], inplace=True)
        all_data.append(match_df)
    df_shifted = pd.concat(all_data, axis=0).reset_index(drop=True)
    return df_shifted

def get_sequence_for_match(df_shifted, match_id):
    """Return (X_sequence, Y_sequence, original_df_of_that_match) for a single match."""
    match_part = df_shifted[df_shifted['Match'] == match_id].copy()
    match_part = match_part.sort_index()

    # Input X
    X_seq = [one_hot_encode(c) for c in match_part['Code']]
    # Label Y (scaled) 
    label_cols = ['PSY_A_next','PSY_B_next','CumPSY_A_next','CumPSY_B_next']
    Y_seq = match_part[label_cols].values

    return X_seq, Y_seq, match_part

def pad_sequence(seq, max_len, feat_dim):
    """Pad a single sequence to (1, max_len, feat_dim)."""
    from tensorflow.keras.preprocessing.sequence import pad_sequences
    seq_np = np.array(seq, dtype='float32')
    seq_padded = pad_sequences([seq_np], maxlen=max_len, dtype='float32', padding='post')
    return seq_padded

def main():
    st.title("Tennis PSY Prediction App (Streamlit)")

    # 1) Let user provide CSV path or use default
    default_path = r"C:\Users\Varu\OneDrive - Universitatea de Medicină, Farmacie, Științe și Tehnologie George Emil Palade din Târgu Mureș\Desktop\Licenta\Licenta\Tenis Data\PSY files\PSY values + processed codes - complete.csv"
    csv_path = st.text_input("CSV file path:", value=default_path)
    if not os.path.isfile(csv_path):
        st.error("CSV path is invalid. Please provide a correct path.")
        return

    # 2) Load data
    df = load_data(csv_path)

    # SHIFT
    df_shifted = get_shifted_df(df)

    # We'll re-fit a label scaler here 
    label_scaler = create_label_scaler(df_shifted)

    # 3) Load the trained model
    try:
        model = load_scaler_and_model()
    except Exception as e:
        st.error(f"Error loading model: {e}")
        return

    # We need the max_len used in training to pad sequences the same way
    # or we can guess it from ml_pipeline logs. 
    # A simple approach: find the max length from the entire df_shifted.
    # It's not guaranteed the same if train/test differ,
    # but let's do it for now.
    match_lengths = df_shifted.groupby('Match').size().values
    max_len = match_lengths.max()

    # 4) Let user pick a match ID from a dropdown
    unique_matches = df_shifted['Match'].unique()
    chosen_match_id = st.selectbox("Select a Match ID to predict:", unique_matches)

    # 5) Retrieve that match's sequence
    X_seq, Y_seq, match_part = get_sequence_for_match(df_shifted, chosen_match_id)

    # 6) Pad X_seq to shape (1, max_len, 6)
    X_padded = pad_sequence(X_seq, max_len=max_len, feat_dim=6)

    # 7) Predict
    pred_scaled = model.predict(X_padded)
    # pred_scaled shape = (1, max_len, 4)

    # Convert to 2D
    pred_scaled_2d = pred_scaled[0]  # shape (max_len, 4)

    # The real Y_seq is shape (T, 4) but we also need to pad it to compare 
    # or just do partial comparison for the first T steps.
    T = len(X_seq)  # actual timesteps for this match
    pred_scaled_2d = pred_scaled_2d[:T]  # ignore the padded region

    # Invert scaling
    pred_inverted = label_scaler.inverse_transform(pred_scaled_2d)

    # Actual scaled Y
    Y_actual_scaled = Y_seq  # shape (T, 4)
    # Invert
    Y_actual_inverted = label_scaler.inverse_transform(Y_actual_scaled)

    # 8) Plot predicted vs actual
    st.subheader(f"Predictions for Match {chosen_match_id}")

    # We'll do a matplotlib figure
    fig, ax = plt.subplots(figsize=(8,5))

    # We'll plot PSY_A_next (pred vs actual) as an example, and you can add more lines
    ax.plot(range(T), Y_actual_inverted[:,0], label='Actual PSY_A')
    ax.plot(range(T), pred_inverted[:,0], label='Predicted PSY_A')

    # Optionally, show PSY_B, etc.
    ax.plot(range(T), Y_actual_inverted[:,1], label='Actual PSY_B', linestyle='--')
    ax.plot(range(T), pred_inverted[:,1], label='Predicted PSY_B', linestyle='--')

    ax.set_xlabel('Time Step')
    ax.set_ylabel('PSY Values')
    ax.set_title('PSY Next-Step Prediction')
    ax.legend()

    st.pyplot(fig)


if __name__ == "__main__":
    main()
