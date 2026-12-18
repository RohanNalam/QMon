"""Synthetic tests for the TCGdex entity matcher. No network or private files needed."""
import unittest
from entities import generation, norm_name, norm_number, match


def card(cid, local, name, sid, artist='A', dex=(1,)):
    return dict(id=cid, localId=local, name=name, illustrator=artist, dexId=list(dex), set=dict(id=sid, name=sid))


def product(pid, name, number, group):
    return dict(product_id=pid, name=name, number=number, group_id=group, expansion=str(group), year='2020')


class EntityTests(unittest.TestCase):
    def test_generation_bounds(self):
        self.assertEqual([generation(d) for d in (1, 151, 152, 251, 252, 809, 810, 905, 906, 1025)],
                         [1, 1, 2, 2, 3, 7, 8, 8, 9, 9])
        self.assertIsNone(generation(0))
        self.assertIsNone(generation(None))

    def test_normalization(self):
        self.assertEqual(norm_number('008/012'), '8')
        self.assertEqual(norm_number('SWSH013'), 'SWSH13')
        self.assertEqual(norm_number('TG29/TG30'), 'TG29')
        self.assertEqual(norm_name('Sandile - 216/198'), 'sandile')
        self.assertEqual(norm_name('Zacian - 015 [Staff]'), 'zacian')
        self.assertEqual(norm_name('Golisopod GX (Secret)'), 'golisopod gx')
        self.assertEqual(norm_name('Charizard-EX'), norm_name('Charizard EX'))

    def test_set_vote_and_conflict(self):
        cards = [card(f's1-{i}', str(i), f'Mon{i}', 's1', dex=(i,)) for i in range(1, 6)]
        cards.append(card('s2-3', '3', 'Other', 's2'))
        study = [product(i, f'Mon{i}', f'{i:03d}/005', 10) for i in range(1, 6)]
        study.append(product(99, 'Different Name', '004/005', 10))
        links, accepted = match(study, cards)
        self.assertEqual(accepted[10], ['s1'])
        self.assertEqual(links[3]['status'], 'matched')
        self.assertEqual(links[3]['tcgdex_id'], 's1-3')
        self.assertEqual(links[3]['dex'], [3])
        self.assertEqual(links[99]['status'], 'name_conflict')
        self.assertNotIn('dex', links[99])

    def test_reprint_requires_unique_identity(self):
        cards = [card('a-7', '7', 'Pikachu', 'a', 'X', (25,)), card('b-7', '7', 'Pikachu', 'b', 'Y', (25,)),
                 card('c-9', '9', 'Eevee', 'c', 'Z', (133,))]
        study = [product(1, 'Pikachu - 7/100 (League Promo)', '007/100', 50),
                 product(2, 'Eevee [Staff]', '009/100', 50)]
        links, _ = match(study, cards)
        self.assertEqual(links[1]['status'], 'ambiguous')       # two different illustrators
        self.assertEqual(links[2]['status'], 'matched_reprint')
        self.assertEqual(links[2]['dex'], [133])


if __name__ == '__main__':
    unittest.main()
