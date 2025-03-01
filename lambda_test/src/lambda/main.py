import sys
import os

def lambda_handler(event, context):
    print("SYS PATH:", sys.path)
    return {"message": "Hello, Lambda!"}