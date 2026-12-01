import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from shotboard.ingest import (TEAMS, current_season, last_seasons, parse_game_log,
                              parse_next_game, parse_roster, parse_score_games,
                              publish_public, update_all)


class FakeClient:
    """Synthetic fixture only; never shipped to the production data folder."""
    def __init__(self, failing=None):
        self.failing = set(failing or [])
        self.calls = []
    def get(self, route):
        self.calls.append(route)
        if route in self.failing:
            raise RuntimeError('simulated feed outage')
        parts = route.split('/')
        if route.startswith('/roster/'):
            team, season = parts[2], parts[3]
            i = list(TEAMS).index(team)
            return {
                'forwards': [
                    {'id':10000 + i*20 + p, 'firstName': {'default':'Skater'},
                     'lastName': {'default':f'{team}{p}'}, 'positionCode':'C',
                     'headshot':'https://assets.nhle.com/example.jpg'} for p in range(12)
                ], 'defensemen':[], 'goalies':[]}
        if route.startswith('/player/'):
            pid=int(parts[2]); s=int(parts[4]);
            shots = [0, 2, 3, 4, 1]
            return {'gameLog': [
                {'gameId':s*10000+i, 'gameDate':f'{str(s)[:4]}-11-{str(25+i).zfill(2)}',
                 'teamAbbrev':'NYR', 'opponentAbbrev':'BOS', 'homeRoadFlag':'R' if i%2 else 'H',
                 'shots':shots[i], 'toi':'16:37'} for i in range(5)
            ]}
        if route.startswith('/score/'):
            date=parts[2]
            if date!='2026-11-30': return {'games':[]}
            return {'games':[{
                'id':2026020343, 'gameType':2, 'gameState':'OFF', 'gameDate':date,
                'homeTeam':{'abbrev':'NYR','sog':25},
                'awayTeam':{'abbrev':'BOS','sog':38}}]}
        if route.startswith('/club-schedule-season/'):
            team=parts[2]
            opp='BOS' if team!='BOS' else 'NYR'
            return {'games':[{'id':2026020800, 'gameType':2,
                   'gameState':'FUT','startTimeUTC':'2026-12-04T00:00:00Z',
                   'homeTeam':{'abbrev':team},'awayTeam':{'abbrev':opp}}]}
        raise ValueError(route)


class ParsingTests(unittest.TestCase):
    def test_current_season(self):
        self.assertEqual(current_season(dt.date(2026,12,1)),20262027)
        self.assertEqual(current_season(dt.date(2027,2,1)),20262027)
        self.assertEqual(last_seasons(20262027),[20262027,20252026,20242025])

    def test_zero_shots_counted_and_missing_shots_skipped(self):
        fixture={'gameLog':[
            {'gameId':2026020200, 'gameDate':'2026-10-11', 'shots':0,'homeRoadFlag':'H'},
            {'gameId':2026020201, 'gameDate':'2026-10-12', 'shots':None},
            {'gameId':2026020202, 'gameDate':'2026-10-13', 'shots':3,'homeRoadFlag':'R'}]}
        rows=parse_game_log(fixture,20262027)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[1]['shots'],0)
        self.assertEqual(rows[0]['ha'],'A')

    def test_nonfinal_scores_and_preseason_excluded(self):
        base={'gameType':2,'gameState':'OFF','gameDate':'2026-11-15', 'id':100,
              'homeTeam':{'abbrev':'TOR','sog':28},'awayTeam':{'abbrev':'BOS','sog':31}}
        preseason={**base,'id':102,'gameType':1}
        live={**base,'id':103,'gameState':'LIVE'}
        missing={**base,'id':104,'homeTeam':{'abbrev':'TOR'}}
        rows=parse_score_games({'games':[base,preseason,live,missing]},20262027)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['homeShots'],28)

    def test_past_schedule_excluded(self):
        raw={'games':[{'gameType':2,'id':12,'gameState':'FUT',
            'startTimeUTC':'2026-11-01T18:00:00Z',
            'homeTeam':{'abbrev':'NYR'},'awayTeam':{'abbrev':'BOS'}},
            {'gameType':2,'id':13,'gameState':'FUT',
            'startTimeUTC':'2026-12-10T18:00:00Z',
            'homeTeam':{'abbrev':'NYR'},'awayTeam':{'abbrev':'BOS'}}]}
        ref=dt.datetime(2026,12,1,tzinfo=dt.timezone.utc)
        self.assertEqual(parse_next_game(raw,'NYR',ref)['gameId'],13)

class IntegrationTests(unittest.TestCase):
    def test_full_import_then_failure_preserves_existing_stats(self):
        with tempfile.TemporaryDirectory() as work:
            data=Path(work)
            client=FakeClient()
            result=update_all(data,client=client,today=dt.date(2026,12,1), workers=5)
            self.assertEqual(result['failures'],0)
            self.assertEqual(result['active_players'],32*12)
            self.assertEqual(result['players'],32*12)
            self.assertEqual(result['season'],20262027)
            snapshot=json.loads((data/'index.json').read_text())
            skater=snapshot['players'][0]
            self.assertEqual(len(skater['games']),5)
            self.assertIn(0,[g['shots'] for g in skater['games']])
            self.assertEqual(snapshot['teams']['NYR']['sogAllowed'][0]['allowed'],38)
            self.assertEqual(snapshot['teams']['BOS']['sogAllowed'][0]['allowed'],25)
            self.assertEqual(snapshot['teams']['NYR']['nextGame']['opp'],'BOS')
            self.assertTrue((data/'players'/f'{skater["id"]}.json').exists())
            # Historical seasons cached on the second import, current refresh only.
            second=FakeClient(failing={'/player/10000/game-log/20262027/2'})
            result=update_all(data,client=second,today=dt.date(2026,12,2), workers=3)
            self.assertGreater(result['failures'],0)
            self.assertEqual(result['active_players'],32*12)
            detail=json.loads((data/'players'/'10000.json').read_text())
            self.assertEqual(len(detail['seasons']['20262027']),5)
            self.assertFalse(any('/20252026/' in c for c in second.calls))
            after=json.loads((data/'index.json').read_text())
            self.assertEqual(after['dataStatus'],'partial')

if __name__ == '__main__':
    unittest.main()
