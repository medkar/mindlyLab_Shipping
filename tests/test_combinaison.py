# Variante d'annonce reconnue pour un article commande (photo et nom « Dans les commandes »).
# Fonction pure : rien n'est copie, aucune base ouverte.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.catalogue import combinaison_article as ca

PROPS = ["Stickers color / Couleur autocollants", "Stand / Socle"]
LIGNES = [["Black / Noir", "Black / Noir"], ["Black / Noir", "White / Blanc"],
          ["Classic / Classique", "Black / Noir"], ["Classic / Classique", "White / Blanc"]]


def cmd(autoc, socle, *autres):
    return [[PROPS[0], autoc], [PROPS[1], socle], *autres]


# Le meme « Black / Noir » existe pour les autocollants et pour le socle : il ne compte qu'une fois.
assert ca(LIGNES, cmd("Classic / Classique", "Black / Noir"), PROPS) == "black / noir | classic / classique"
assert ca(LIGNES, cmd("Black / Noir", "White / Blanc"), PROPS) == "black / noir | white / blanc"
assert ca(LIGNES, cmd("Black / Noir", "Black / Noir"), PROPS) == "black / noir | black / noir"
assert ca(LIGNES, cmd("Classic / Classique", "White / Blanc"), PROPS) == "classic / classique | white / blanc"
# personnalisation ignoree, casse ignoree
assert ca(LIGNES, cmd("classic / classique", "BLACK / NOIR", ["Personalization", "Bob"]), PROPS) == "black / noir | classic / classique"
# sans les noms des proprietes : chaque valeur de la commande ne sert qu'une fois
assert ca(LIGNES, cmd("Classic / Classique", "Black / Noir")) == "black / noir | classic / classique"
# nom de propriete different dans la commande (renomme sur Etsy depuis) : les valeurs suffisent
assert ca(LIGNES, [["Couleur", "Black / Noir"], ["Socle", "White / Blanc"]], PROPS) == "black / noir | white / blanc"
# annonce a une seule propriete, annonce sans variante, rien qui corresponde
assert ca([["Black / Noir"], ["White / Blanc"]], [["Stand / Socle", "White / Blanc"]], ["Stand / Socle"]) == "white / blanc"
assert ca([[]], [], []) == ""
assert ca(LIGNES, cmd("Gold", "Black / Noir"), PROPS) is None
print("OK")
