"""
Main orchestrator for the Context Engine.
Coordinates routing, retrieval, fusion, reranking, and prompt construction.
"""
from context_engine.models.mcp_context import MCPContext
from context_engine.retrievers.session_memory_retriever import SessionMemoryStore
from context_engine.router.context_router import ContextRouter
from context_engine.models.context_query import ContextQuery, OmQueryEvent
from context_engine.models.context_response import ContextResponse
from context_engine.models.context_chunk import ContextChunk
from context_engine.fusion.context_fuser import ContextFuser
from context_engine.fusion.prompt_builder import PromptBuilder
from context_engine.fusion.reranker import ChunkReranker
from context_engine.config.context_config import ContextConfig

from typing import List, Optional
from context_engine.retrievers.base import BaseRetriever


class ContextEngineService:
    def __init__(self, session_store: SessionMemoryStore, router: ContextRouter, retriever_factory):
        self.session_memory_retriever = session_store
        self.router = router
        self.retriever_factory = retriever_factory
        self.fuser = ContextFuser()
        self.reranker = ChunkReranker()
        self.prompt_builder = PromptBuilder()

    def run(self, query_event:OmQueryEvent) -> ContextResponse:
        """
        Executes the full context pipeline:
        - Builds query object
        - Uses router to determine retrievers
        - Instantiates retrievers via factory
        - Runs all retrievers
        - Fuses and reranks all retrieved chunks
        - Builds prompt and returns ContextResponse
        """

        # 1️⃣ Build query object
        mcp_context: Optional[MCPContext] = self.session_memory_retriever.load_session_context(query_event.session_id)

        # 2. If not found, create new MCPContext from event
        if not mcp_context:
            mcp_context = MCPContext(
                session_id=query_event.session_id,
                business_id=query_event.business_id,
                user_id=query_event.user_id,
                query=query_event.query,
                data_type=query_event.data_type,
                debug_mode=query_event.debug_mode
            )
            self.session_memory_retriever.save_context(mcp_context)
        if not mcp_context.intent or not mcp_context.data_type:
            intent, data_type = infer_intent_and_data_type(mcp_context.query)
            mcp_context.intent = intent
            mcp_context.data_type = data_type
        # 2️⃣ Ask router which retrievers to use
        retriever_classes = self.router.route(mcp_context)

        # 3️⃣ Instantiate retrievers via factory
        retrievers: List[BaseRetriever] = self.retriever_factory.build_retrievers(retriever_classes, context_query)

        # 4️⃣ Collect all retrieved context chunks
        all_chunks: List[ContextChunk] = []
        for retriever in retrievers:
            chunks = retriever.retrieve(context_query)
            all_chunks.extend(chunks)

        # 5️⃣ Fuse, rerank, and trim if needed
        fused_chunks = self.fuser.fuse(all_chunks)
        ranked_chunks = self.reranker.rerank(fused_chunks)
        final_chunks = ranked_chunks[:ContextConfig.MAX_CHUNKS]
        # History
        # Compression
        # Agent(🧠) → Optional: invoked ** every
        # N
        # turns ** to
        # update: - `mcp_context.slim_summary` - `BusinessSummaries`
        # table(long - term
        # memory)
        # 6️⃣ Build prompt (optional, for LLM use)
        prompt = self.prompt_builder.build(final_chunks)

    #     LLM
    #     Call(Bedrock)
    #     → Generates
    #     final
    #     insight, forecast, or answer

    #  Save
    # Memory(`SessionMemoryStore`)
    # → Store:
    # - Updated
    # MCPContext
    # - Turn
    # history
    # - Slim
    # summary( if needed)
    # - Retrieved
    # context
    # IDs
        #Return response object
        return ContextResponse(
            summary=prompt,
            chunks=final_chunks
        )