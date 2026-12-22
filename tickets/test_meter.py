from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import patch
import requests
from django.core.cache import cache
from django.db import close_old_connections
from django.test import TransactionTestCase
from .meter import invoke
from .models import Policy, ModelCall


class BudgetTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.config=Policy.objects.create(pk=1)

    def response(self):
        response=requests.Response()
        response.status_code=200
        response._content=b'{"result":{"usage":{"total_tokens":23}}}'
        return response

    def test_cache_and_switch(self):
        with patch("tickets.meter.requests.post",return_value=self.response()) as send:
            for _ in range(2):
                invoke("brief","https://example.invalid",json={"source":"demo"})
            self.assertEqual(send.call_count,1)
            self.assertEqual(ModelCall.objects.get(cached=False).tokens,23)
            self.assertIsNone(ModelCall.objects.get(cached=True).tokens)
            self.config.disabled_features=["brief"]
            self.config.save()
            with self.assertRaises(requests.RequestException):
                invoke("brief","https://example.invalid",json={"source":"demo"})
            self.assertEqual(send.call_count,1)

    def test_reserved_capacity(self):
        waiting=Barrier(3,timeout=5)
        released=[Event(),Event()]
        def fake(url,**kwargs):
            if url!="client":
                waiting.wait()
                released[int(url)].wait(8)
            return self.response()
        def call(i):
            try:
                return invoke("rewrite",str(i)).status_code
            finally:
                close_old_connections()
        with patch("tickets.meter.requests.post",side_effect=fake), ThreadPoolExecutor(max_workers=2) as pool:
            tasks=[pool.submit(call,i) for i in range(2)]
            try:
                waiting.wait()
                with self.assertRaises(requests.RequestException):
                    invoke("rewrite","2")
                self.assertEqual(invoke("answer","client").status_code,200)
            finally:
                for i,event in enumerate(released):
                    event.set()
                    self.assertEqual(tasks[i].result(timeout=5),200)
        self.assertEqual(ModelCall.objects.count(),4)
