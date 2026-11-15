from dotenv import load_dotenv
from openelectricity import OEClient

load_dotenv()

with OEClient() as client:
    print("client ok")