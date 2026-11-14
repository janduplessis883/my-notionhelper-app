import json
import unittest
from unittest.mock import patch

import requests
from streamlit.testing.v1 import AppTest


class ChatTests(unittest.TestCase):
    def test_stream_and_new_conversation(self):
        app = AppTest.from_file('embed_chat.py').run()
        self.assertEqual(len(app.chat_input), 1)
        session_id = app.session_state['n8n_session_id']
        events = [
            {'type': 'begin'},
            {'type': 'item', 'content': 'Hello'},
            {'type': 'item', 'content': '!'},
            {'type': 'end'},
        ]
        with patch('requests.post') as post:
            response = post.return_value.__enter__.return_value
            response.iter_lines.return_value = iter(
                json.dumps(event).encode() for event in events
            )
            app.chat_input[0].set_value('Hi').run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state['n8n_messages'][-1]['content'], 'Hello!')
            self.assertEqual(post.call_args.kwargs['json']['sessionId'], session_id)
            self.assertEqual(post.call_args.kwargs['json']['chatInput'], 'Hi')
        app.button[0].click().run()
        self.assertEqual(app.session_state['n8n_messages'], [])
        self.assertNotEqual(app.session_state['n8n_session_id'], session_id)

    def test_plain_json_response(self):
        from embed_chat import response_chunks
        self.assertEqual(list(response_chunks([b'{"output": "Hello"}'])), ['Hello'])

    def test_rejects_invalid_response(self):
        from embed_chat import response_chunks
        with self.assertRaises(ValueError):
            list(response_chunks([b'firstEntryJson']))

    def test_timeout_shows_error_without_saving_a_reply(self):
        app = AppTest.from_file('embed_chat.py').run()
        with patch('requests.post', side_effect=requests.Timeout):
            app.chat_input[0].set_value('Hello').run()
        self.assertFalse(app.exception)
        self.assertIn('timed out', app.error[0].value)
        self.assertEqual(len(app.session_state['n8n_messages']), 1)


if __name__ == '__main__':
    unittest.main()
