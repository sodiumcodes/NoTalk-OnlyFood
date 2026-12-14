"""
Chat API endpoints for Cafe Chatbot.
Responsibilities:
    - Validate customer sessions.
    - Persist incoming customer messages.
    - Execute the LangGraph workflow.
    - Save diet and allergy preferences so they survive a restart.
    - Persist assistant responses.
Preference handling, follow-up questions and cart warnings live in the graph, not here.
"""

import logging
from uuid import UUID
from fastapi import Depends, HTTPException, Request
from langchain_core.messages import HumanMessage
from sqlalchemy.orm import Session
from app.api.v1.router import chat_router as router
from app.core.guardrails import validate_input, validate_output
from app.core.rate_limit import chat_ip_limiter, chat_limiter
from app.database.connection import get_db
from app.database.models.cafe import Cafe
from app.schemas.chat_schema import (
    ChatRequest,
    ChatResponse,
    ChatSuggestion,
    SavedPreferences,
    SelectableOptionGroup,
)
from app.services import cart_service
from app.services.chat_service import get_chat_history, save_chat_message, to_langchain_messages
from app.services.menu_service import get_cafe_menu_summary
from app.services.specials_service import todays_specials
from app.services.session_service import load_preferences, save_preferences, validate_session_active

logger = logging.getLogger(__name__)


async def _save_preferences_after_failure(graph, config: dict, db: Session, session_id: UUID) -> None:
    """Keep what the customer just told us even though the turn failed."""
    try:
        state = await graph.aget_state(config)
        save_preferences(db, session_id, state.values)
    except Exception:
        # The original failure is the one to report.
        logger.exception("Could not save preferences for session %s", session_id)


@router.post("", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> ChatResponse:
    """
    Process a customer message through the LangGraph workflow.
    The customer's message is persisted before graph execution.
    The assistant's response is persisted only after successful generation.
    """
    session_id: UUID = payload.session_id
    # Rate limit per session, with a higher cap per client IP.
    chat_limiter.check(request, key=f"session:{session_id}")
    chat_ip_limiter.check(request)

    # Input guardrails run before anything is stored or sent to the LLM.
    check = validate_input(payload.message)
    if not check.allowed:
        if check.is_refusal:
            return ChatResponse(session_id=session_id, response=check.message)
        raise HTTPException(status_code=400, detail=check.message)

    # Session errors (404/409/410) are mapped by the shared exception handler.
    chat_session = validate_session_active(db=db, session_id=session_id, slide_activity=True)
    cafe_id = chat_session.cafe_id

    save_chat_message(db=db, session_id=session_id, role="user", content=payload.message)

    graph = request.app.state.graph
    # Every customer session maps to one LangGraph thread. The DB session is passed for cart changes
    # made by chat; config is never saved in the checkpoint.
    config = {"configurable": {"thread_id": str(session_id), "db": db}}

    try:
        # With a checkpoint only the new message is needed; otherwise restore stored history.
        graph_state = await graph.aget_state(config)
        if graph_state.values:
            graph_messages = [HumanMessage(content=payload.message)]
        else:
            graph_messages = to_langchain_messages(get_chat_history(db=db, session_id=session_id, limit=None))

        cafe = db.get(Cafe, cafe_id)
        # Replies are checked, and dish questions answered, from the session cafe's menu.
        cafe_menu = [
            {**item, "price": str(item.get("price", ""))}
            for item in get_cafe_menu_summary(db=db, cafe_id=cafe_id)
        ]
        cart = cart_service.cart_snapshot(db, session_id, cafe_id=cafe_id)

        saved_preferences = load_preferences(chat_session)

        graph_input = {
            "user_query": payload.message,
            "messages": graph_messages,
            "selected_options": payload.selected_options.model_dump() if payload.selected_options else None,
            "cart_lines": [{"name": line.name, "allergens": line.allergens} for line in cart.lines],
            "cafe_id": cafe_id,
            "cafe_name": cafe.name if cafe else "our cafe",
            "cafe_tagline": cafe.tagline if cafe else None,
            "cafe_cuisine": cafe.cuisine if cafe else None,
            "cafe_info": (cafe.info if cafe else None) or {},
            "cafe_menu": cafe_menu,
            # The database wins over in-memory state, which a restart or another worker can leave behind.
            **saved_preferences,
        }
        if not graph_state.values.get("last_suggested"):
            # The visit opens with these cards, so "the second one" can already mean one of them.
            graph_input["last_suggested"] = [
                {"id": item["id"], "name": item["name"]}
                for item in todays_specials(
                    db, cafe_id,
                    saved_preferences.get("dietary_preference", "no_preference"),
                    saved_preferences.get("allergens"),
                )
            ]

        try:
            result = await graph.ainvoke(graph_input, config=config)
        except Exception:
            await _save_preferences_after_failure(graph, config, db, session_id)
            raise

        # A failure here fails the turn: silently forgetting an allergy is not acceptable.
        save_preferences(db, session_id, result)

        response_text = result.get("response")
        if not isinstance(response_text, str) or not response_text.strip():
            raise RuntimeError("LangGraph did not return a valid response.")

        # Output guardrails run before the reply is stored or returned.
        response_text = validate_output(response_text, available_menu_items=cafe_menu)
        save_chat_message(db=db, session_id=session_id, role="assistant", content=response_text)

        suggestions = [
            ChatSuggestion.from_item(item)
            for item in result.get("retrieved_items") or []
            if "id" in item and "name" in item
        ]

        options = result.get("options")
        return ChatResponse(
            session_id=session_id,
            response=response_text,
            suggestions=suggestions,
            options=SelectableOptionGroup.model_validate(options) if options else None,
            # Re-read: the chat may have changed the cart.
            cart=cart_service.cart_snapshot(db, session_id, cafe_id=cafe_id),
            preferences=SavedPreferences.from_state(result),
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception("Chat processing failed for session %s", session_id)
        raise HTTPException(
            status_code=503,
            detail="Unable to process your message right now. Please try again.",
        ) from exc
