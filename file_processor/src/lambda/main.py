import sys
import os

def lambda_handler(event, context):
    print("message:Hello, Lambda!")
    return {"message": "Hello, Lambda!"}