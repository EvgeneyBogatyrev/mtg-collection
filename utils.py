import requests


'''
def get_scryfall_autocomplete(query : str):
    """
    Return all possible card names from given query using Scryfall auto-complete
    """

    scryfall_url = 'https://api.scryfall.com/cards/autocomplete'
    response = requests.get(scryfall_url, params={'q': query})

    if response.status_code == 200:
        suggestions = response.json().get('data', [])
    else:
        suggestions = []

    return suggestions
'''


def get_scryfall_autocomplete(query, language='en'):
    if language == 'en':
        # Use official autocomplete for English
        url = 'https://api.scryfall.com/cards/autocomplete'
        params = {'q': query}
    else:
        # Use /cards/search with lang:<lang> query for other languages
        url = 'https://api.scryfall.com/cards/search'
        params = {'q': f'lang:{language} {query}'}

    try:
        response = requests.get(url, params=params)
        print("Response", response)
        if response.status_code == 200:
            data = response.json()

            # Handle differently based on endpoint
            if language == 'en':
                return data.get('data', [])
            else:
                seen = set()
                # Return printed names for user-friendly autocomplete
                return [
                    card['printed_name'] for card in data.get('data', [])
                    if 'printed_name' in card and not card['printed_name'] in seen and not seen.add(card['printed_name'])
                ]
    except Exception as e:
        print("Autocomplete error:", e)

    return []
