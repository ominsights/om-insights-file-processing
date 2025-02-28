#!/usr/bin/env python3
from aws_cdk import App, Environment
from infrastructure.network_stack import NetworkStack

def main():
    app = App()
    env = Environment(account=app.account, region=app.region)

    NetworkStack(app, "OmInsightsNetworkStack", env=env)

    app.synth()

if __name__ == "__main__":
    main()