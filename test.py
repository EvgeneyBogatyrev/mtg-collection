from app import db, Card  # adjust import as needed

with app.app_context():
    cards = Card.query.all()
    for card in cards:
        print(card.name, card.set_name, card.quantity)