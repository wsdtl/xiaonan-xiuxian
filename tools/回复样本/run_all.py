import pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
scripts = [
    "prepare_test_db.py",
    "prepare_cases.py",
    "capture_view.py",
    "capture_explore_real.py",
    "capture_team_full.py",
    "append_team_full.py",
    "capture_replay.py",
    "append_replay.py",
    "capture_retreat_real.py",
    "capture_retreat_full.py",
    "append_retreat_full.py",
    "capture_gather_real.py",
    "capture_gather_full.py",
    "append_gather_full.py",
    "capture_mining_full.py",
    "append_mining_full.py",
    "capture_trade_real.py",
    "capture_najie_real.py",
    "capture_race_real.py",
    "capture_alchemy_real.py",
    "seed_craft_success.py",
    "capture_craft_real.py",
    "capture_travel_real.py",
    "capture_hosting_real.py",
    "capture_map_real.py",
    "capture_duel_real.py",
    "capture_duel_expired.py",
    "append_duel_expired.py",
    "capture_sectwar_real.py",
    "capture_sect_expired.py",
    "append_sect_expired.py",
    "capture_reports_real.py",
    "capture_reports_cap.py",
    "append_reports_cap.py",
]
for name in scripts:
    print("==", name)
    subprocess.run([PY, "-X", "utf8", str(pathlib.Path(__file__).parent / name)], cwd=ROOT, check=True)
print("ALL DONE")
