# Registry/register.py
#
# This file is where you register all LangChain-compatible retrievers, agents, and tools.
#
# Role:
#   • Contains a list of LangChain Tool or Runnable instances that are available for use within the application.
#   • Utilizes metadata, such as intent and data_type, to facilitate routing and selection of appropriate tools.
#
# Future Enhancements:
#   • Implement auto-loading of tools based on YAML configuration files or folder names to streamline tool management.
#   • Introduce a plugin-based registry system to allow for dynamic tool registration, potentially tailored for specific SMBs (Small and Medium-sized Businesses) or regions.
#   • Incorporate graph-based workflows using a LangGraphExecutor to enable more complex and interconnected processing pipelines.