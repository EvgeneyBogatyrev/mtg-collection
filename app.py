from flask import Flask, render_template, request, jsonify, redirect, url_for, make_response
from flask_sqlalchemy import SQLAlchemy
from flask import render_template_string
import os
import requests
from utils import get_scryfall_autocomplete
from collections import defaultdict


app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(os.path.abspath(os.path.dirname(__file__)), 'mtg.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# Define the Card model
class Card(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    set_name = db.Column(db.String(50))
    quantity = db.Column(db.Integer, default=1)
    image_url = db.Column(db.String(100))
    foil = db.Column(db.Boolean, default=False)
    language = db.Column(db.String(2), default='en')
    scryfall_url = db.Column(db.String(200))
    price = db.Column(db.Float, default=0)
    collector_number = db.Column(db.Integer, nullable=False)
    cmc = db.Column(db.Integer, nullable=True)
    card_type = db.Column(db.String(100), nullable=True)
    color = db.Column(db.String(100), nullable=True)


class DeckCard(db.Model):
    __tablename__ = 'deck_card'
    id = db.Column(db.Integer, primary_key=True)
    deck_id = db.Column(db.Integer, db.ForeignKey('deck.id'))
    card_id = db.Column(db.Integer, db.ForeignKey('card.id'))
    quantity = db.Column(db.Integer, default=1)
    sideboard = db.Column(db.Boolean, default=False)

    deck = db.relationship('Deck', back_populates='cards')
    card = db.relationship('Card')


class Deck(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    # add more fields like user_id if needed

    cards = db.relationship('DeckCard', back_populates='deck', cascade='all, delete-orphan')
    
    def to_text(self):
        main_counts = defaultdict(int)
        side_counts = defaultdict(int)

        for deck_card in self.cards:
            name = deck_card.card.name
            if deck_card.sideboard:
                side_counts[name] += deck_card.quantity
            else:
                main_counts[name] += deck_card.quantity

        lines = [f"{qty} {name}" for name, qty in sorted(main_counts.items())]
        if side_counts:
            lines.append("")  # blank line between main and sideboard
            lines.append("// Sideboard")
            lines += [f"{qty} {name}" for name, qty in sorted(side_counts.items())]

        return "\n".join(lines)
    
    @property
    def most_expensive_card(self):
        return max((dc.card for dc in self.cards), 
                  key=lambda card: card.price or 0, 
                  default=None)
    
    @property
    def most_expensive_card_image(self):
        card = self.most_expensive_card
        return card.image_url if card else None
    
    @property
    def most_expensive_card_price(self):
        card = self.most_expensive_card
        return card.price if card else None
    
    @property
    def sideboard_count(self):
        return sum(dc.quantity for dc in self.cards if dc.sideboard)
    
    @property
    def total_value(self):
        return sum((dc.card.price or 0) * dc.quantity for dc in self.cards)
    
    @property
    def card_count(self):
        return sum(dc.quantity for dc in self.cards if not dc.sideboard)
    

 # Create the database
with app.app_context():
    db.create_all()

# Homepage
@app.route('/')
def home():
    return render_template('index.html')

# Search API

@app.route('/search')
def search():
    query = request.args.get('q', '').strip()
    sort = request.args.get('sort_type', '').strip()
    page = int(request.args.get('page', 1))
    per_page = 20  # cards per page, adjust as you want

    all_cards = Card.query.filter(Card.name.ilike(f"%{query}%")).all()

    # Sorting
    if sort == "name_asc":
        all_cards.sort(key=lambda c: c.name.lower())
    elif sort == "name_desc":
        all_cards.sort(key=lambda c: c.name.lower(), reverse=True)
    elif sort == "price_asc":
        all_cards.sort(key=lambda c: c.price or 0)
    elif sort == "price_desc":
        all_cards.sort(key=lambda c: c.price or 0, reverse=True)
    elif sort == "quantity_asc":
        all_cards.sort(key=lambda c: c.quantity)
    elif sort == "quantity_desc":
        all_cards.sort(key=lambda c: c.quantity, reverse=True)
    elif sort == "cmc_asc":
        all_cards.sort(key=lambda c: c.cmc)
    elif sort == "cmc_desc":
        all_cards.sort(key=lambda c: c.cmc, reverse=True)
    elif sort == "color":
        color_order = {'W': 0, 'U': 1, 'B': 2, 'R': 3, 'G': 4, 'C': 5, 'M': 6}
        
        def color_key(card):
            color = card.color or 'C'
            if len(color) > 1:
                return (color_order['M'], card.cmc or 0)  # Multicolor
            return (color_order.get(color, 5), card.cmc or 0)

        all_cards.sort(key=lambda c: color_key(c))


    # Pagination
    total_cards = len(all_cards)
    total_pages = (total_cards + per_page - 1) // per_page

    start = (page - 1) * per_page
    end = start + per_page
    page_cards = all_cards[start:end]

    return render_template('card_list.html', cards=page_cards, page=page, total_pages=total_pages, query=query, sort=sort)


# Add new card
@app.route('/add', methods=['POST'])
def add_card():
    data = request.form
    name = data.get('name', '').strip()
    set_name = data.get('set', '').strip().split("|")[0]
    quantity = data.get('quantity', 0, type=int)
    foil = data.get('foil', False, type=bool)
    language = data.get('language', 'en', type=str)
    scryfall_url = data.get('scryfall_uri', '', type=str)
    collector_number = data.get('collector_number', '', type=str)

    # Check quantity is positive
    if quantity <= 0:
        return '<div style="color: red;">Quantity must be positive</div>'
    
    if quantity >= 20:
        return '<div style="color: red;">Too many copies of the same card</div>'

    # Validate name using Scryfall autocomplete
    suggestions = get_scryfall_autocomplete(name)

    if name not in suggestions:
        return '<div style="color: red;">Invalid card name (not recognized by Scryfall)</div>'

    existing_card = Card.query.filter_by(name=name, set_name=set_name, foil=foil, language=language, collector_number=collector_number).first()
    if existing_card:
        existing_card.quantity += quantity
    else:
        # Create new card
        with app.test_request_context(f'/card_image_for_set?name={name}&set={set_name}&col_number={collector_number}'):
            image_response = card_image_for_set()
            if isinstance(image_response, tuple):  # error
                return f'<div style="color: red;">{image_response}</div>'
            
        scryfall_res = requests.get(f'https://api.scryfall.com/cards/{set_name}/{collector_number}')

        usd_price = None
        usd_foil_price = None
        cmc = None
        colors = None
        supertype = None
        if scryfall_res.status_code == 200:
            card_json = scryfall_res.json()
            prices = scryfall_res.json().get('prices', {})
            usd_price = prices.get('usd')
            usd_foil_price = prices.get('usd_foil')

            # Extract CMC, colors and type line
            cmc = card_json.get('cmc')
            raw_colors = card_json.get('colors')
            if raw_colors is None:
                faces = card_json.get('card_faces')
                main_face = faces[0]
                raw_colors = main_face["colors"]
            


            colors_list = raw_colors if raw_colors else []
            colors = ",".join(colors_list) if colors_list else "C"  # use "C" for colorless

            type_line = card_json.get('type_line', '')  # e.g., "Legendary Creature — Elf Druid"
            if type_line:
                supertype = type_line.split("—")[0].strip()  # Only take the part before em dash
        
        price = usd_price
        if foil:
            price = usd_foil_price

        image_url = image_response.get_json().get("image_url", "")
        new_card = Card(name=name, set_name=set_name, quantity=quantity, 
                        image_url=image_url, foil=foil, language=language, 
                        scryfall_url=scryfall_url, price=price, collector_number=collector_number,
                        cmc=cmc, color=colors, card_type=supertype)
        db.session.add(new_card)

    db.session.commit()
    return '<div style="color: green;">Card added successfully!</div>'

@app.route('/autocomplete')
def autocomplete():
    query = request.args.get('name', '').strip()
    language = request.args.get('language', 'en')

    if not query:
        return jsonify([])

    suggestions = get_scryfall_autocomplete(query, language=language) 
    return jsonify(suggestions)


@app.route('/delete/<int:card_id>', methods=['DELETE'])
def delete_card(card_id):
    card = Card.query.get(card_id)
    if card:
        db.session.delete(card)
        db.session.commit()

        return '<div style="color: green; margin-bottom: 10px;">Card deleted successfully!</div>'

    return 'Card not found', 404


@app.route('/get_sets')
def get_sets():
    name = request.args.get('name', '').strip()
    if not name:
        return jsonify([])

    # Search for all printings of this card
    search_url = 'https://api.scryfall.com/cards/search'
    params = {
        'q': f'!"{name}"',
        'unique': 'prints',
        'order': 'released',
        'dir': 'desc'
    }

    response = requests.get(search_url, params=params)
    if response.status_code != 200:
        return jsonify([])

    cards = response.json().get('data', [])
    seen_codes = set()

    sets = []
    for card in cards:
        code = card.get('set')
        set_name = card.get('set_name')
        if code and code not in seen_codes:
            sets.append({'code': code, 'name': set_name})
            seen_codes.add(code)

    return jsonify(sets)


@app.route('/card_info')
def card_info():
    name = request.args.get('name', '')
    language = request.args.get('language', 'en')

    if not name:
        return jsonify({'error': 'No name provided'}), 400

    # Query Scryfall with language
    params = {'q': f'!"{name}"'}
    if language != 'en':
        params['q'] = f'lang:{language} !" {name}"'
    res = requests.get('https://api.scryfall.com/cards/search', params=params)
    if res.status_code != 200:
        return jsonify({'error': 'Card not found'}), 404

    card_data = res.json()['data'][0]

    english_name = card_data.get('name')
    image_url = card_data.get('image_uris', {}).get('normal')
    prints_uri = card_data.get('prints_search_uri')

    # Now fetch all sets for this card
    set_res = requests.get(prints_uri)
    sets = []
    if set_res.status_code == 200:
        for card in set_res.json().get('data', []):
            sets.append({'code': card['set'], 'name': card['set_name'], 'collector_number' : card['collector_number']})

    # Extract prices
    prices = card_data.get('prices', {})
    usd_price = prices.get('usd')
    usd_foil_price = prices.get('usd_foil')

    return jsonify({
        'name': english_name,
        'language': language,
        'image_url': image_url,
        'sets': sets,
        'scryfall_uri': card_data.get('scryfall_uri'),
        'price_usd': usd_price,
        'price_usd_foil': usd_foil_price
    })



@app.route('/card_image_for_set')
def card_image_for_set():
    name = request.args.get('name', '').strip()
    set_code = request.args.get('set', '').strip()
    collection_number = request.args.get('col_number', '').strip()
    if not name or not set_code or not collection_number:
        return jsonify({'error': 'Missing parameters'}), 400

    resp = requests.get(
        f'https://api.scryfall.com/cards/{set_code.lower()}/{collection_number}'
    )
    if resp.status_code != 200:
        return jsonify({'error': 'Card not found'}), 404

    card = resp.json()
    if 'image_uris' in card:
        image_url = card['image_uris']['normal']
    else:
        image_url = card['card_faces'][0]['image_uris']['normal']

    return jsonify({'image_url': image_url})


@app.route('/update_quantity/<int:card_id>', methods=['POST'])
def update_quantity(card_id):
    card = Card.query.get(card_id)
    if not card:
        return 'Card not found', 404

    try:
        new_quantity = int(request.form.get('quantity', card.quantity))
        if new_quantity <= 0:
            return '<div style="color: red;">Quantity must be positive</div>', 400

        card.quantity = new_quantity
        db.session.commit()
        return render_template('card_item.html', card=card)
    except ValueError:
        return '<div style="color: red;">Invalid quantity</div>', 400


# Update collection prices:
@app.route('/update_prices', methods=['POST'])
def update_prices():

    cards = Card.query.all()
    updated = 0
    for card in cards:
        try:
            scryfall_res = requests.get(f'https://api.scryfall.com/cards/{card.set_name}/{card.collector_number}')
            usd_price = None
            usd_foil_price = None
            if scryfall_res.status_code == 200:
                prices = scryfall_res.json().get('prices', {})
                usd_price = prices.get('usd')
                usd_foil_price = prices.get('usd_foil')

            price = usd_price
            if card.foil:
                price = usd_foil_price
            old_price = card.price

            card.price = price

            if float(card.price) != float(old_price):
                updated += 1

        except Exception as e:
            print(f"Failed to update price for {card.name} [{card.set_name}] ({card.language}): {e}")
            continue

    db.session.commit()
    return f'<div style="color: green;">Updated prices for {updated} cards.</div>'


@app.route('/toggle_foil/<int:card_id>', methods=['POST'])
def toggle_foil(card_id):
    card = Card.query.get(card_id)
    if not card:
        return 'Card not found', 404

    card.foil = not card.foil
    db.session.commit()
    return '', 204  # No content; update is silent
 

@app.route('/decks')
def deck_list():
    decks = Deck.query.all()
    return render_template('deck_list.html', decks=decks)


@app.route('/decks/create', methods=['POST'])
def create_deck():
    deck_name = request.form.get('name', '').strip()
    if not deck_name:
        return 'Deck name is required', 400

    deck = Deck(name=deck_name)
    db.session.add(deck)
    db.session.commit()
    return render_template('edit_deck.html', deck=deck)

def get_deck_parts(deck_cards):
    # Group cards
    lands = []
    non_lands = []
    sideboard = []
    for dc in deck_cards:
        if dc.sideboard:
            sideboard.append(dc)
        elif 'land' in dc.card.card_type.lower():
            lands.append(dc)
        else:
            non_lands.append(dc)

    # Sort by mana cost
    lands.sort(key=lambda dc: dc.card.cmc)         # Use card.cmc (converted mana cost)
    non_lands.sort(key=lambda dc: dc.card.cmc)
    sideboard.sort(key=lambda dc: dc.card.cmc)

    context = {
        'lands': lands,
        'non_lands': non_lands,
        'sideboard': sideboard,
    }

    return context


@app.route('/deck/<int:deck_id>')
def edit_deck(deck_id):
    deck = Deck.query.get_or_404(deck_id)
    deck_cards = deck.cards

    for card in deck_cards[:]:
        if card.card is None:
            deck_card = DeckCard.query.filter_by(deck_id=deck.id, card_id=card.card_id).first()
            if deck_card:
                db.session.delete(deck_card)

    db.session.commit()  # Important to commit deletions

    deck_cards = deck.cards

    context = get_deck_parts(deck_cards)
    
    return render_template('edit_deck.html', deck=deck, lands=context["lands"], 
                           non_lands=context["non_lands"], sideboard=context["sideboard"])


@app.route('/deck_search/<int:deck_id>')
def deck_search(deck_id):
    query = request.args.get('q', '')
    deck = Deck.query.get_or_404(deck_id)
    cards = Card.query.filter(Card.name.ilike(f"%{query}%")).all()
    return render_template('partials/search_results.html', cards=cards, deck=deck)


@app.route('/sort_deck/<int:deck_id>', methods=['GET'])
def sort_deck(deck_id):
    deck = Deck.query.get(deck_id)

    sort_by = request.args.get('sort_by', 'mana')

    if sort_by == 'color':
        # Define color identity sort order (WUBRG)
        color_order = {'W': 0, 'U': 1, 'B': 2, 'R': 3, 'G': 4, 'C': 5, 'M': 6}
        
        def color_key(card):
            color = card.color or 'C'
            if len(color) > 1:
                return (color_order['M'], card.cmc or 0)  # Multicolor
            return (color_order.get(color, 5), card.cmc or 0)

        context = get_deck_parts(deck.cards)

        lands = sorted(context["lands"], key=lambda dc: color_key(dc.card))
        non_lands = sorted(context["non_lands"], key=lambda dc: color_key(dc.card))
        sideboard = sorted(context["sideboard"], key=lambda dc: color_key(dc.card))



    else:
        context = get_deck_parts(deck.cards)
        lands = sorted(context["lands"], key=lambda dc: dc.card.cmc or 0)
        non_lands = sorted(context["non_lands"], key=lambda dc: dc.card.cmc or 0)
        sideboard = sorted(context["sideboard"], key=lambda dc: dc.card.cmc or 0)

    return render_template(
        'partials/deck_cards.html',
        deck=deck,
        lands=lands,
        non_lands=non_lands,
        sideboard=sideboard,
        sort_by=sort_by
    )

@app.route('/add_card_to_deck/<int:deck_id>/<int:card_id>', methods=['POST'])
def add_card_to_deck(deck_id, card_id, quantity=1):
    deck = Deck.query.get(deck_id)
    if not deck:
        return 'Deck not found', 404

    if not card_id or quantity <= 0:
        return 'Invalid card or quantity', 400
    
    card = Card.query.get(card_id)

    is_sideboard = request.form.get('sideboard') == 'true'

    existing = DeckCard.query.filter_by(deck_id=deck.id, card_id=card_id, sideboard=is_sideboard).first()
    existing_main = DeckCard.query.filter_by(deck_id=deck.id, card_id=card_id, sideboard=False).first()
    existing_side = DeckCard.query.filter_by(deck_id=deck.id, card_id=card_id, sideboard=True).first()

    total_quantity = 0
    if existing_main:
        total_quantity += existing_main.quantity
    if existing_side:
        total_quantity += existing_side.quantity

    if card.quantity >= total_quantity + quantity:
        if existing:
            existing.quantity += quantity
        else:
            deck_card = DeckCard(deck_id=deck.id, card_id=card_id, quantity=quantity, sideboard=is_sideboard)
            db.session.add(deck_card)

    db.session.commit()

    context = get_deck_parts(deck.cards)
    
    html = render_template(
        'partials/deck_cards.html',
        deck=deck,
        lands=context["lands"],
        non_lands=context["non_lands"],
        sideboard=context["sideboard"],
        sort_by="mana"
    )

    response = make_response(html)
    response.headers['HX-Trigger'] = 'refresh-panel'
    return response


@app.route('/remove_card_from_deck/<int:deck_id>/<int:card_id>', methods=['POST'])
def remove_card_from_deck(deck_id, card_id):
    deck = Deck.query.get_or_404(deck_id)

    is_sideboard = request.form.get('sideboard') == 'true'

    deck_card = DeckCard.query.filter_by(deck_id=deck.id, card_id=card_id, sideboard=is_sideboard).first_or_404()
    
    if deck_card.quantity > 1:
        deck_card.quantity -= 1
    else:
        db.session.delete(deck_card)
    
    db.session.commit()

    context = get_deck_parts(deck.cards)

    html = render_template(
        'partials/deck_cards.html',
        deck=deck,
        lands=context["lands"],
        non_lands=context["non_lands"],
        sideboard=context["sideboard"],
        sort_by="mana"
    )

    response = make_response(html)
    response.headers['HX-Trigger'] = 'refresh-panel'
    return response


@app.route('/remove_deck/<int:deck_id>', methods=['POST'])
def remove_deck(deck_id):
    deck = Deck.query.get_or_404(deck_id)
    db.session.delete(deck)
    db.session.commit()
    
    # Get all remaining decks to display
    remaining_decks = Deck.query.all()
    return render_template('partials/available_decks.html', decks=remaining_decks)


@app.route('/decks/<int:deck_id>/rename', methods=['POST'])
def rename_deck(deck_id):
    deck = Deck.query.get_or_404(deck_id)
    new_name = request.form.get('name', '').strip()
    if not new_name:
        # Optional: handle empty name error, e.g. flash message or abort
        print(400, description="Deck name cannot be empty")
    deck.name = new_name
    db.session.commit()
    # Redirect back to edit page after rename
    return redirect(url_for('edit_deck', deck_id=deck.id))

@app.route("/deck_text_panel/<int:deck_id>")
def get_deck_text_panel(deck_id):
    deck = Deck.query.get_or_404(deck_id)
    return render_template("partials/deck_text_panel.html", deck=deck)

@app.context_processor
def utility_processor():
    return dict(get_decks_with_card=get_decks_with_card)

def get_decks_with_card(card_id):
    """
    Returns a list of deck names that contain the specified card.
    
    Args:
        card_id (int): The ID of the card to search for
        
    Returns:
        list: A list of deck names that contain the card
    """
    # Query all DeckCard entries that reference this card
    deck_cards = DeckCard.query.filter_by(card_id=card_id).all()
    
    # Get unique deck IDs from the results
    deck_ids = {dc.deck_id for dc in deck_cards}
    
    # Query all decks with those IDs
    decks = Deck.query.filter(Deck.id.in_(deck_ids)).all()
    
    # Extract and return just the deck names
    return [deck.name for deck in decks]


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)