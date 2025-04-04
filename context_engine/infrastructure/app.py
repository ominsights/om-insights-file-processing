from aws_cdk import App
from context_engine.infrastructure.context_engine_stack import ContextEngineStack

app = App()
ContextEngineStack(app, "ContextEngineStack")
app.synth()