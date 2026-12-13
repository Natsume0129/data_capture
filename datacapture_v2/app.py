import argparse
from pathlib import Path
from experiment.ui import run

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Facial expression capture / 表情采集 / 表情収録')
    parser.add_argument('--lang', choices=['zh', 'ja', 'en'], default='zh')
    args = parser.parse_args()
    raise SystemExit(run(Path(__file__).resolve().parent, args.lang))
