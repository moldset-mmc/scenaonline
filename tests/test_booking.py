"""Booking core: slots, requests, statuses."""
import os
from unittest.mock import patch
import unittest

from scena_web import booking


def store():
    return booking.Store(booking.Config(local_path=':memory:'))


class BookingTests(unittest.TestCase):
    def setUp(self):
        self.store = store()
        self.addCleanup(lambda: self.store._local.close())
        def seed(db):
            db.execute("INSERT INTO salon(id,slug,name) VALUES('s','demo','Studio')")
            for i in range(4):
                master, service = f'master-{i}', f'service-{i}'
                db.execute("INSERT INTO master(id,salon_id,name) VALUES(?,'s',?)", (master, f'Master {i}'))
                db.execute("INSERT INTO service(id,salon_id,title,duration_min) VALUES(?,'s',?,60)",
                           (service, f'Service {i}'))
                db.execute("INSERT INTO master_service VALUES(?,?)", ('master-0', service))
            db.execute("INSERT INTO workhour VALUES('master-0',1,540,1140)")
        self.store.run(seed)
        clock = patch.object(booking.time, 'time', return_value=1795132800)
        clock.start()
        self.addCleanup(clock.stop)

    def test_no_implicit_routes(self):
        for prefix in ('', 'SCENA_TURSO_', 'SCENA_INTAKE_'):
            env = {prefix + 'TURSO_DATABASE_URL': 'libsql://test.invalid',
                   prefix + 'TURSO_AUTH_TOKEN': 'example'}
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(booking.booking_routes(), [])
                self.assertEqual(booking.Config.from_env().database, '')

    def test_explicit_store_only(self):
        for env in ({}, {'SCENA_BOOKING_DB_PATH': ':memory:'},
                    {'SCENA_BOOKING_TURSO_URL': 'libsql://test.invalid'},
                    {'SCENA_BOOKING_TURSO_TOKEN': 'example'}):
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(booking.booking_routes(), [])
        for env in ({'SCENA_BOOKING_DB_PATH': 'local.db'},
                    {'SCENA_BOOKING_TURSO_URL': 'libsql://test.invalid',
                     'SCENA_BOOKING_TURSO_TOKEN': 'example'}):
            with patch.dict(os.environ, env, clear=True):
                paths = {path for path, _ in booking.booking_routes()}
                self.assertIn('/api/booking/request', paths)
                self.assertNotIn('/api/booking/seed', paths)

    def test_seed_lists_masters_and_services(self):
        data = booking.services(self.store, 'demo')
        self.assertEqual(data['salon']['name'], 'Studio')
        self.assertEqual(len(data['masters']), 4)
        self.assertEqual(len(data['services']), 4)
        first = [s for s in data['services'] if s['title'] == 'Service 0'][0]
        self.assertEqual(first['duration_min'], 60)
        self.assertIn('master-0', first['masters'])

    def test_slots_respect_hours_and_duration(self):
        # 2026-11-24 is a Tuesday; hours 09:00-19:00
        found = booking.slots(self.store, 'demo', 'master-0', 'service-0', '2026-11-24', now=0)
        self.assertTrue(found)
        self.assertEqual(found[0]['label'], '09:00')
        self.assertEqual(found[-1]['label'], '18:00')
        self.assertTrue(all(s['end'] - s['start'] == 3600 for s in found))

    def test_no_slots_on_closed_day(self):
        # 2026-11-23 is a Monday; the seed has no Monday hours
        self.assertEqual(booking.slots(self.store, 'demo', 'master-0', 'service-0', '2026-11-23', now=0), [])

    def test_request_blocks_its_slot(self):
        day = '2026-11-24'
        free = booking.slots(self.store, 'demo', 'master-0', 'service-0', day, now=0)
        start = free[0]['start']
        created = booking.create_request(self.store, {
            'salon': 'demo', 'master': 'master-0', 'service': 'service-0', 'start': start,
            'name': 'Анна', 'phone': '+373 69 000 000'})
        self.assertEqual(created['status'], 'new')
        self.assertEqual(created['end'] - created['start'], 3600)
        after = booking.slots(self.store, 'demo', 'master-0', 'service-0', day, now=0)
        self.assertNotIn(start, [s['start'] for s in after])

    def test_same_slot_twice_is_busy(self):
        day = '2026-11-24'
        start = booking.slots(self.store, 'demo', 'master-0', 'service-1', day, now=0)[0]['start']
        payload = {'salon': 'demo', 'master': 'master-0', 'service': 'service-1',
                   'start': start, 'name': 'Анна', 'phone': '+37369000000'}
        booking.create_request(self.store, payload)
        with self.assertRaises(LookupError):
            booking.create_request(self.store, payload)

    def test_cancel_frees_the_slot(self):
        day = '2026-11-24'
        start = booking.slots(self.store, 'demo', 'master-0', 'service-1', day, now=0)[0]['start']
        created = booking.create_request(self.store, {
            'salon': 'demo', 'master': 'master-0', 'service': 'service-1',
            'start': start, 'name': 'Анна', 'phone': '+37369000000'})
        booking.set_status(self.store, 'demo', created['id'], 'cancelled')
        again = booking.slots(self.store, 'demo', 'master-0', 'service-1', day, now=0)
        self.assertIn(start, [s['start'] for s in again])

    def test_validation_rejects_short_phone_and_bad_date(self):
        with self.assertRaises(ValueError):
            booking.create_request(self.store, {'salon': 'demo', 'master': 'master-0',
                                                'service': 'service-1', 'start': 1,
                                                'name': 'Анна', 'phone': '12'})
        with self.assertRaises(ValueError):
            booking.slots(self.store, 'demo', 'master-0', 'service-1', '17.11.2026', now=0)

    def test_list_requests_for_day(self):
        day = '2026-11-24'
        start = booking.slots(self.store, 'demo', 'master-0', 'service-1', day, now=0)[0]['start']
        booking.create_request(self.store, {'salon': 'demo', 'master': 'master-0',
                                            'service': 'service-1', 'start': start,
                                            'name': 'Анна', 'phone': '+37369000000'})
        rows = booking.list_requests(self.store, 'demo', day)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['name'], 'Анна')
        self.assertEqual(rows[0]['master_name'], 'Master 0')
        self.assertEqual(booking.list_requests(self.store, 'demo', '2026-11-25'), [])

    def test_notification_text_names_salon_and_time(self):
        day = '2026-11-24'
        start = booking.slots(self.store, 'demo', 'master-0', 'service-1', day, now=0)[0]['start']
        created = booking.create_request(self.store, {'salon': 'demo', 'master': 'master-0',
                                                      'service': 'service-1', 'start': start,
                                                      'name': 'Анна', 'phone': '+37369000000'})
        text = booking.notification_text(created)
        self.assertIn('Studio', text)
        self.assertIn('Анна', text)
        self.assertIn('09:00', text)


if __name__ == '__main__':
    unittest.main()
