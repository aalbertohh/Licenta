###############################################
# ml_pipeline.py
###############################################
import numpy as np
import pandas as pd
import os
from sklearn.preprocessing import MinMaxScaler
from tensorflow.keras import layers, models
from tensorflow.keras.preprocessing.sequence import pad_sequences
from tensorflow.keras.callbacks import Callback

# ============================
# 1) CUSTOM CALLBACK
# ============================
class PrintLogsCallback(Callback):
    """
    Prints training loss (and optionally other metrics) at each epoch end.
    This is our 'simplest real-time approach' - we just display logs in console.
    """
    def on_epoch_end(self, epoch, logs=None):
        loss = logs.get('loss')
        val_loss = logs.get('val_loss')
        print(f"Epoch {epoch+1} - loss: {loss:.4f} - val_loss: {val_loss:.4f}")


def prepare_data_and_train(
    csv_path,
    test_ratio=0.3,       # 70-30 train/test split
    lstm_units=64,
    batch_size=8,
    epochs=10
):
    ################################################
    # 2) LOAD CSV WITH HEADER
    ################################################
    # Adjust encoding if needed
    df = pd.read_csv(csv_path, header=0)  # 'Match,Code,PSY_A,PSY_B,CumPSY_A,CumPSY_B'
    print("Initial data shape:", df.shape)

    # Let's see a sample
    print(df.head(10))

    ################################################
    # 3) REMOVE SEPARATOR ROWS
    #    which look like '2,,,,,' etc.
    ################################################
    # We'll define a function to detect if a row is valid
    # A valid row has non-empty 'Code' (A1..B3)
    def is_valid_row(row):
        # row is a Series
        code_val = row['Code']
        # Check if code is among known codes
        valid_codes = {'A1','A2','A3','B1','B2','B3'}
        return code_val in valid_codes

    # Filter out separator rows
    df = df[df.apply(is_valid_row, axis=1)]
    df = df.reset_index(drop=True)
    print("After removing separator rows, shape:", df.shape)

    ################################################
    # 4) CONVERT COLUMNS TO NUMERIC (IF NOT ALREADY)
    ################################################
    numeric_cols = ['PSY_A','PSY_B','CumPSY_A','CumPSY_B']
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    # Drop rows with any NaN
    df.dropna(subset=numeric_cols, inplace=True)
    df.reset_index(drop=True, inplace=True)

    ################################################
    # 5) SHIFT LABELS FOR NEXT-STEP PREDICTION
    ################################################
    # We want code(t) to predict [PSY_A, PSY_B, CumPSY_A, CumPSY_B](t+1).
    # Easiest way: group by match, shift the columns by -1,
    # then remove the last row of each group.

    # We'll do it in multiple steps:
    all_data = []
    unique_matches = df['Match'].unique()

    for m_id in unique_matches:
        match_df = df[df['Match'] == m_id].copy()
        match_df.sort_index(inplace=True)  # ensure order is same as file or row index

        # SHIFT the numeric columns up by 1 row
        # these become the "label" for the previous row
        match_df['PSY_A_next'] = match_df['PSY_A'].shift(-1)
        match_df['PSY_B_next'] = match_df['PSY_B'].shift(-1)
        match_df['CumPSY_A_next'] = match_df['CumPSY_A'].shift(-1)
        match_df['CumPSY_B_next'] = match_df['CumPSY_B'].shift(-1)

        # Drop the last row because it doesn't have a next-step label
        match_df.dropna(subset=['PSY_A_next','PSY_B_next','CumPSY_A_next','CumPSY_B_next'], inplace=True)

        all_data.append(match_df)

    df_shifted = pd.concat(all_data, axis=0).reset_index(drop=True)
    print("After shifting for next-step, shape:", df_shifted.shape)

    ################################################
    # 6) ONE-HOT ENCODE THE CODE
    ################################################
    valid_codes = ['A1','A2','A3','B1','B2','B3']
    code_to_idx = {c: i for i, c in enumerate(valid_codes)}

    def one_hot_encode(code):
        vec = [0]*6
        idx = code_to_idx[code]
        vec[idx] = 1
        return vec

    df_shifted['CodeVec'] = df_shifted['Code'].apply(one_hot_encode)

    # Our input is CodeVec (6D)
    # Our label is [PSY_A_next, PSY_B_next, CumPSY_A_next, CumPSY_B_next]

    ################################################
    # 7) SCALING
    ################################################
    # We'll do MinMax scaling on the *label* columns
    # because the input is just 0/1 for CodeVec, which doesn't need scaling.
    label_scaler = MinMaxScaler()
    label_cols = ['PSY_A_next','PSY_B_next','CumPSY_A_next','CumPSY_B_next']
    label_scaler.fit(df_shifted[label_cols])
    df_shifted[label_cols] = label_scaler.transform(df_shifted[label_cols])

    ################################################
    # 8) GROUP INTO SEQUENCES BY MATCH
    ################################################
    X_sequences = []
    y_sequences = []
    match_ids_list = []

    for m_id in df_shifted['Match'].unique():
        match_part = df_shifted[df_shifted['Match'] == m_id]
        # Sort by index or some time step if needed
        match_part = match_part.sort_index()

        seq_X = match_part['CodeVec'].tolist()  # each element is a 6D one-hot
        seq_Y = match_part[label_cols].values.tolist()  # each is 4D

        X_sequences.append(seq_X)
        y_sequences.append(seq_Y)
        match_ids_list.append(m_id)

    print(f"Number of match sequences: {len(X_sequences)}")

    ################################################
    # 9) TRAIN/TEST SPLIT (by match)
    ################################################
    match_ids_array = np.array(match_ids_list)
    np.random.shuffle(match_ids_array)
    split_index = int(len(match_ids_array)*(1 - test_ratio))

    train_ids = match_ids_array[:split_index]
    test_ids  = match_ids_array[split_index:]

    train_X, train_Y = [], []
    test_X, test_Y   = [], []

    train_id_set = set(train_ids)

    for seqX, seqY, m_id in zip(X_sequences, y_sequences, match_ids_list):
        if m_id in train_id_set:
            train_X.append(seqX)
            train_Y.append(seqY)
        else:
            test_X.append(seqX)
            test_Y.append(seqY)

    print(f"Train matches: {len(train_X)}, Test matches: {len(test_X)}")

    ################################################
    # 10) PAD SEQUENCES
    ################################################
    from tensorflow.keras.preprocessing.sequence import pad_sequences

    max_len = max(len(x) for x in (train_X + test_X))
    print("Max sequence length:", max_len)

    # Prepare arrays for training
    # We'll have shape = (num_sequences, max_len, input_dim)
    trainX_padded = pad_sequences([np.array(x) for x in train_X],
                                  maxlen=max_len, dtype='float32', padding='post')
    trainY_padded = pad_sequences([np.array(y) for y in train_Y],
                                  maxlen=max_len, dtype='float32', padding='post')

    testX_padded = pad_sequences([np.array(x) for x in test_X],
                                 maxlen=max_len, dtype='float32', padding='post')
    testY_padded = pad_sequences([np.array(y) for y in test_Y],
                                 maxlen=max_len, dtype='float32', padding='post')

    print("trainX shape:", trainX_padded.shape)  # (N, max_len, 6)
    print("trainY shape:", trainY_padded.shape)  # (N, max_len, 4)

    ################################################
    # 11) BUILD LSTM MODEL
    ################################################
    input_dim = 6   # one-hot size
    output_dim = 4  # PSY_A_next, PSY_B_next, CumPSY_A_next, CumPSY_B_next

    model = models.Sequential()
    # Use Masking to ignore padded timesteps (which are all zeros in input)
    model.add(layers.Masking(mask_value=0.0, input_shape=(max_len, input_dim)))
    model.add(layers.LSTM(lstm_units, return_sequences=True))
    model.add(layers.TimeDistributed(layers.Dense(output_dim, activation='linear')))

    model.compile(optimizer='adam', loss='mse', metrics=['mae'])
    model.summary()

    ################################################
    # 12) TRAIN
    ################################################
    # We'll do a small validation split of the train set (e.g., 20%)
    print_cb = PrintLogsCallback()
    history = model.fit(
        trainX_padded, trainY_padded,
        validation_split=0.2,
        epochs=epochs,
        batch_size=batch_size,
        callbacks=[print_cb]
    )

    ################################################
    # 13) EVALUATE ON TEST
    ################################################
    loss, mae = model.evaluate(testX_padded, testY_padded, verbose=1)
    print(f"\nFinal Test Loss (MSE): {loss:.4f}, Test MAE: {mae:.4f}")

    # Save the model
    model.save("my_lstm_model.h5")
    print("Model saved as my_lstm_model.h5")

    # Return objects we might need in the Streamlit app
    return model, label_scaler, max_len, input_dim, output_dim


if __name__ == "__main__":
    # Adapt the path to your CSV here
    csv_path = r"C:\Users\Varu\OneDrive - Universitatea de Medicină, Farmacie, Științe și Tehnologie George Emil Palade din Târgu Mureș\Desktop\Licenta\Licenta\Tenis Data\PSY files\PSY values + processed codes - complete.csv"

    # Call the training procedure
    model, label_scaler, max_len, inp_dim, out_dim = prepare_data_and_train(
        csv_path=csv_path,
        test_ratio=0.3,
        lstm_units=64,
        batch_size=8,
        epochs=10
    )
