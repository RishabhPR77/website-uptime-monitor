from pathlib import Path
from secrets import token_urlsafe

path = Path(".env")
if not path.exists():
    with path.open("x", encoding="utf-8") as file:
        file.write(f"APP_SECRET={token_urlsafe(48)}\n")
    print("Created .env with a generated application secret.")
else:
    print(".env already exists.")
