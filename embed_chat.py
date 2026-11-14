"""Run with: streamlit run embed_chat.py."""

import json
from collections.abc import Iterable, Iterator
from uuid import uuid4

import requests
import streamlit as st


CHAT_URL = (
    "https://n8n-with-ai-assistant-ht1q.srv1395197.hstgr.cloud"
    "/webhook-test/19c9a673-d20b-4d1a-8891-096092332b17"
)

def response_chunks(lines: Iterable[bytes]) -> Iterator[str]:
    """Read n8n JSON event streams or a regular JSON agent response."""
    buffered = []
    streaming = False
    for line in lines:
        if not line.strip():
            continue
        text = line.decode("utf-8")
        try:
            event = json.loads(text)
        except json.JSONDecodeError:
            if streaming:
                raise ValueError("The workflow returned an invalid chat event.") from None
            buffered.append(text)
            continue
        if isinstance(event, dict) and event.get("type") in (
            "begin", "item", "end", "error"
        ):
            streaming = True
            if event["type"] == "error":
                raise ValueError("The n8n agent reported an error. Check its execution log.")
            if event["type"] == "item" and isinstance(event.get("content"), str):
                yield event["content"]
        else:
            buffered.append(text)
    if not streaming:
        try:
            data = json.loads("\n".join(buffered))
        except json.JSONDecodeError:
            raise ValueError(
                "The webhook did not return a chat response. Check the n8n response configuration."
            ) from None
        if isinstance(data, list) and len(data) == 1:
            data = data[0]
        if isinstance(data, dict):
            for key in ("output", "text"):
                if isinstance(data.get(key), str) and data[key].strip():
                    yield data[key]
                    return
        raise ValueError("The workflow response needs an 'output' or 'text' field.")


def stream_reply(prompt: str, session_id: str) -> Iterator[str]:
    """Send once: automatic retries could duplicate workflow actions."""
    with requests.post(
        CHAT_URL,
        json={"action": "sendMessage", "sessionId": session_id, "chatInput": prompt},
        timeout=(10, 120),
        stream=True,
    ) as response:
        response.raise_for_status()
        yield from response_chunks(response.iter_lines(chunk_size=1))


def main() -> None:
    st.set_page_config(
        page_title="AI assistant chat", page_icon=":material/chat:", layout="centered"
    )
    st.title("AI assistant chat")
    st.caption("Chat directly with your n8n AI assistant.")

    if "n8n_messages" not in st.session_state:
        st.session_state.n8n_messages = []
    if "n8n_session_id" not in st.session_state:
        st.session_state.n8n_session_id = str(uuid4())

    if st.button("New chat", icon=":material/add_comment:"):
        st.session_state.n8n_messages = []
        st.session_state.n8n_session_id = str(uuid4())
        st.rerun()

    for message in st.session_state.n8n_messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    if prompt := st.chat_input("Send a message", key="chat_prompt"):
        st.session_state.n8n_messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            try:
                with st.spinner("Thinking…"):
                    reply = st.write_stream(
                        stream_reply(prompt, st.session_state.n8n_session_id)
                    )
                if not isinstance(reply, str) or not reply.strip():
                    raise ValueError("The workflow returned an empty reply.")
            except requests.Timeout:
                st.error("The assistant timed out. The workflow may still be running.")
            except requests.RequestException:
                st.error("Could not reach the assistant. Check the n8n workflow and connection.")
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state.n8n_messages.append(
                    {"role": "assistant", "content": reply}
                )


if __name__ == "__main__":
    main()
