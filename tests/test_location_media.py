"""Regression checks for location controls and free-hosted photo limits."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import audit
import service
from fastapi.testclient import TestClient


class LocationChecks(unittest.TestCase):
    def test_geolocation_is_verified_before_labelling_method(self):
        context = MagicMock()
        page = context.new_page.return_value
        page.evaluate.return_value = {
            'latitude': 28.5288, 'longitude': 77.219, 'accuracy': 20
        }
        page.locator.return_value.evaluate_all.return_value = [
            {'url': 'https://www.google.com/maps?cid='+str(n),
             'name': 'Store '+str(n), 'card': 'Store '+str(n)}
            for n in range(1, 4)
        ]
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(audit, 'settle'), patch.object(audit, 'blocked', return_value=None), patch.object(audit, 'capture', return_value={}):
                result = audit.rank_search(context, 'shoe store near me', '28.5288,77.219', Path(directory))
        context.set_geolocation.assert_called_once_with({
            'latitude': 28.5288, 'longitude': 77.219, 'accuracy': 20
        })
        context.grant_permissions.assert_called_once_with(['geolocation'], origin='https://www.google.com')
        self.assertTrue(result['browser_geolocation_verified'])
        self.assertFalse(result['physical_origin_verified'])
        self.assertEqual(result['method'], 'maps_browser_geolocation')
        self.assertEqual(result['inspected_depth'], 3)
        page.close.assert_called_once()

    def test_denied_geolocation_preserves_area_view_method(self):
        context = MagicMock()
        page = context.new_page.return_value
        page.evaluate.return_value = {'error': 'Permission denied'}
        page.locator.return_value.evaluate_all.return_value = []
        with patch.object(audit, 'settle'), patch.object(audit, 'blocked', return_value=None), patch.object(audit, 'capture', return_value={}):
            result = audit.rank_search(context, 'shoes', '28.5288,77.219', Path('/tmp'))
        self.assertFalse(result['browser_geolocation_verified'])
        self.assertEqual(result['method'], 'exploratory_maps_area_view')
        self.assertFalse(result['valid'])


class FreeMediaChecks(unittest.TestCase):
    def test_service_accepts_bounded_sample_and_rejects_larger_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(service, 'ROOT', Path(directory)), patch.object(service, 'MAX_MEDIA', 2), patch.object(service.POOL, 'submit'):
                with TestClient(service.app) as client:
                    token = client.post('/api/session').json()['token']
                    headers = {'Authorization': 'Bearer '+token}
                    body = {'consent': True, 'media_limit': 3, 'rows': [{
                        'store_code': 'TEST', 'maps_url': 'https://www.google.com/maps?cid=123',
                        'keyword': 'shoes'
                    }]}
                    self.assertEqual(client.post('/api/jobs', headers=headers, json=body).status_code, 400)
                    body['media_limit'] = 1
                    self.assertEqual(client.post('/api/jobs', headers=headers, json=body).status_code, 202)
                    self.assertEqual(client.get('/api/health').json()['max_media'], 2)
                service.JOBS.clear()
                service.ATTEMPTS.clear()
