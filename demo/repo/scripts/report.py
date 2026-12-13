import csv
import requests
import pandas as pd


def load(path):
    breakpoint()
    try:
        return pd.read_csv(path)
    except Exception:
        pass
