"""A small fixture catalogue mirroring the demo-relevant part of the seeded menus (foodies-db supabase/seed.sql)."""

from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from foodies_core.models import MenuItem, Restaurant


def uid(name: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"foodies-test/{name}")


# slug: (name, name_ar, cuisine, lat, lng)
RESTAURANTS = {
    "spice-route": ("Spice Route", "مسار التوابل", "indian", 24.69370, 46.68530),
    "tandoor-house": ("Tandoor House", "بيت التندور", "indian", 24.81050, 46.61270),
    "ember-burger": ("Ember Burger Co.", "إمبر برجر", "burger", 24.76230, 46.60110),
    "smash-lab": ("Smash Lab", "مختبر السماش", "burger", 24.74420, 46.65050),
    "bella-napoli": ("Bella Napoli", "بيلا نابولي", "italian", 24.80120, 46.64200),
    "najd-kitchen": ("Najd Kitchen", "مطبخ نجد", "saudi", 24.73420, 46.57530),
    "cedar-olive": ("Cedar & Olive", "الأرز والزيتون", "lebanese", 24.72450, 46.67800),
    "sakura-sushi": ("Sakura Sushi", "ساكورا سوشي", "japanese", 24.76290, 46.64030),
    "green-bowl": ("Green Bowl Co.", "جرين بول", "healthy", 24.82490, 46.64020),
    "qahwa-crumb": ("Qahwa & Crumb", "قهوة وكرمب", "cafe", 24.66800, 46.73300),
}

# restaurant slug → list of (slug, name, category, price, veg, vegan, spice, ingredients, allergens, family, tags)
MENUS = {
    "spice-route": [
        ("butter-chicken", "Butter Chicken", "main", 52, False, False, 1, "chicken,tomato,butter,cream,cashew",
         "dairy,tree_nut", "butter_chicken", "chicken,creamy,curry,rich,comfort"),
        ("chana-masala", "Chana Masala", "main", 38, True, True, 2, "chickpea,tomato,onion,garam masala", "",
         "chana_masala", "chickpea,curry,spicy"),
        ("paneer-butter-masala", "Paneer Butter Masala", "main", 46, True, False, 1, "paneer,tomato,butter,cashew",
         "dairy,tree_nut", "paneer_curry", "paneer,creamy,curry"),
        ("peanut-chaat", "Peanut Chaat", "starter", 22, True, True, 2, "peanut,onion,tomato,lime", "peanut",
         "chaat", "street_food,tangy"),
        ("garlic-naan", "Garlic Naan", "side", 9, True, False, 0, "flour,garlic,butter", "gluten,dairy", "naan",
         "bread,garlicky"),
        ("mango-lassi", "Mango Lassi", "drink", 14, True, False, 0, "mango,yogurt", "dairy", "lassi", "sweet"),
        ("lamb-biryani", "Lamb Biryani", "main", 58, False, False, 2, "lamb,rice,onion,saffron", "dairy", "biryani",
         "lamb,rice"),
        ("chicken-vindaloo", "Chicken Vindaloo", "main", 49, False, False, 3, "chicken,chili,vinegar", "",
         "vindaloo", "chicken,curry,spicy"),
        ("gulab-jamun", "Gulab Jamun", "dessert", 15, True, False, 0, "milk,flour,sugar", "gluten,dairy",
         "gulab_jamun", "sweet"),
    ],
    "tandoor-house": [
        ("murgh-makhani", "Murgh Makhani", "main", 49, False, False, 1, "chicken,tomato,butter,cream,cashew",
         "dairy,tree_nut", "butter_chicken", "chicken,creamy,curry,rich,comfort"),
        ("chicken-65", "Chicken 65", "starter", 28, False, False, 3, "chicken,chili,curry leaves", "",
         "tandoori_chicken", "chicken,fried,spicy"),
        ("palak-paneer", "Palak Paneer", "main", 42, True, False, 1, "paneer,spinach,cream", "dairy",
         "paneer_curry", "paneer,creamy,curry"),
        ("peanut-masala-salad", "Peanut Masala Salad", "starter", 20, True, True, 1, "peanut,onion,tomato",
         "peanut", "chaat", "salad,tangy"),
        ("butter-naan", "Butter Naan", "side", 8, True, False, 0, "flour,butter", "gluten,dairy", "naan", "bread"),
        ("masala-chai", "Masala Chai", "drink", 10, True, False, 0, "tea,milk,cardamom", "dairy", "masala_chai",
         "sweet"),
        ("kulfi", "Pistachio Kulfi", "dessert", 16, True, False, 0, "milk,pistachio,cardamom", "dairy,tree_nut",
         "kulfi", "pistachio,sweet"),
    ],
    "ember-burger": [
        ("double-smash", "Double Smash", "main", 45, False, False, 0, "beef,cheese,bun,pickles",
         "gluten,dairy,sesame", "smash_burger", "beef,burger,grilled,cheesy"),
        ("spicy-jalapeno-smash", "Spicy Jalapeño Smash", "main", 47, False, False, 2, "beef,jalapeno,cheese,bun",
         "gluten,dairy,sesame", "smash_burger", "beef,burger,spicy"),
        ("truffle-fries", "Truffle Fries", "side", 18, True, False, 0, "potato,truffle oil,parmesan", "dairy",
         "fries", "fried,truffle"),
        ("vanilla-shake", "Vanilla Shake", "drink", 19, True, False, 0, "milk,vanilla,ice cream", "dairy",
         "milkshake", "sweet"),
        ("veggie-burger", "Veggie Burger", "main", 39, True, False, 0, "veggie patty,bun,lettuce", "gluten,sesame",
         "veggie_burger", "burger"),
    ],
    "smash-lab": [
        ("classic-smash", "Classic Smash", "main", 42, False, False, 0, "beef,cheese,bun,onion",
         "gluten,dairy,sesame", "smash_burger", "beef,burger,grilled,cheesy"),
        ("nashville-hot-chicken", "Nashville Hot Chicken", "main", 44, False, False, 3, "chicken,cayenne,bun",
         "gluten", "chicken_burger", "chicken,fried,spicy"),
        ("halloumi-burger", "Halloumi Burger", "main", 40, True, False, 0, "halloumi,bun,tomato",
         "gluten,dairy", "veggie_burger", "halloumi,burger"),
        ("sweet-potato-fries", "Sweet Potato Fries", "side", 15, True, True, 0, "sweet potato,salt", "", "fries",
         "fried,sweet"),
        ("cola", "Cola", "drink", 7, True, True, 0, "cola", "", "soft_drink", ""),
    ],
    "bella-napoli": [
        ("margherita-pizza", "Margherita Pizza", "main", 48, True, False, 0, "flour,tomato,mozzarella,basil",
         "gluten,dairy", "margherita_pizza", "pizza,cheesy"),
        ("diavola-pizza", "Diavola Pizza", "main", 55, False, False, 2, "flour,tomato,mozzarella,beef pepperoni",
         "gluten,dairy", "spicy_pizza", "pizza,spicy,beef"),
        ("mushroom-risotto", "Mushroom Risotto", "main", 52, True, False, 0, "rice,mushroom,parmesan", "dairy",
         "risotto", "mushroom,creamy"),
        ("grilled-salmon", "Grilled Salmon", "main", 72, False, False, 0, "salmon,lemon,olive oil", "fish",
         "grilled_fish", "salmon,fish,grilled,light"),
        ("tiramisu", "Tiramisu", "dessert", 28, True, False, 0, "mascarpone,coffee,ladyfingers,egg",
         "gluten,dairy,egg", "tiramisu", "coffee,sweet"),
        ("panna-cotta", "Panna Cotta", "dessert", 24, True, False, 0, "cream,vanilla,berries", "dairy",
         "panna_cotta", "sweet"),
    ],
    "najd-kitchen": [
        ("lamb-kabsa", "Lamb Kabsa", "main", 65, False, False, 1, "lamb,rice,spices", "", "kabsa", "lamb,rice"),
        ("jareesh", "Jareesh", "main", 30, True, False, 0, "cracked wheat,yogurt", "gluten,dairy", "jareesh",
         "comfort"),
        ("pistachio-kunafa", "Pistachio Kunafa", "dessert", 26, True, False, 0, "kataifi,cheese,pistachio",
         "gluten,dairy,tree_nut", "kunafa", "pistachio,sweet"),
        ("luqaimat", "Luqaimat", "dessert", 18, True, False, 0, "flour,date syrup", "gluten", "luqaimat", "sweet"),
        ("saudi-coffee", "Saudi Coffee", "drink", 12, True, True, 0, "coffee,cardamom", "", "saudi_coffee",
         "coffee"),
    ],
    "cedar-olive": [
        ("falafel-wrap", "Falafel Wrap", "main", 28, True, True, 0, "chickpea,tahini,bread", "sesame,gluten",
         "falafel", "chickpea,wrap,fried"),
        ("fattoush", "Fattoush", "starter", 22, True, True, 0, "lettuce,tomato,bread,sumac", "gluten",
         "fattoush", "salad,fresh"),
        ("halloumi-wrap", "Halloumi Wrap", "main", 30, True, False, 0, "halloumi,bread,tomato", "gluten,dairy",
         "grilled_halloumi", "halloumi,wrap"),
        ("chicken-shawarma-plate", "Chicken Shawarma Plate", "main", 42, False, False, 1, "chicken,garlic,rice",
         "", "shawarma", "chicken,garlicky"),
        ("kunafa-nabulsieh", "Kunafa Nabulsieh", "dessert", 24, True, False, 0, "cheese,semolina,pistachio",
         "gluten,dairy,tree_nut", "kunafa", "pistachio,sweet,cheese"),
        ("ayran", "Ayran", "drink", 9, True, False, 0, "yogurt,salt", "dairy", "ayran", "fresh"),
        ("hummus", "Hummus", "starter", 18, True, True, 0, "chickpea,tahini,lemon", "sesame", "hummus",
         "chickpea"),
    ],
    "sakura-sushi": [
        ("salmon-sashimi", "Salmon Sashimi", "main", 48, False, False, 0, "salmon", "fish", "sashimi",
         "salmon,fish,raw,light"),
        ("edamame", "Edamame", "starter", 16, True, True, 0, "soybean,salt", "soy", "edamame", "light"),
        ("miso-soup", "Miso Soup", "starter", 12, True, False, 0, "miso,tofu,seaweed", "soy", "miso_soup", "soup"),
    ],
    "green-bowl": [
        ("falafel-bowl", "Falafel Bowl", "main", 36, True, True, 0, "chickpea,quinoa,tahini", "sesame", "falafel",
         "chickpea,bowl"),
        ("spicy-chickpea-bowl", "Spicy Chickpea Bowl", "main", 34, True, True, 2, "chickpea,rice,chili", "",
         "buddha_bowl", "chickpea,spicy,bowl"),
        ("salmon-poke-bowl", "Salmon Poke Bowl", "main", 54, False, False, 0, "salmon,rice,soy sauce",
         "fish,soy,sesame", "poke_bowl", "salmon,bowl"),
        ("green-salad", "Green Salad", "starter", 24, True, True, 0, "lettuce,cucumber,olive oil", "",
         "green_salad", "salad,light"),
        ("peanut-satay-bowl", "Peanut Satay Bowl", "main", 38, True, True, 1, "tofu,peanut,rice", "peanut,soy",
         "buddha_bowl", "tofu,bowl,nutty"),
    ],
    "qahwa-crumb": [
        ("iced-spanish-latte", "Iced Spanish Latte", "drink", 19, True, False, 0, "coffee,milk,condensed milk",
         "dairy", "iced_coffee", "coffee,sweet"),
        ("pistachio-croissant", "Pistachio Croissant", "dessert", 17, True, False, 0, "flour,butter,pistachio",
         "gluten,dairy,tree_nut", "croissant", "pistachio,sweet"),
    ],
}


def _split(s: str) -> list[str]:
    return [x for x in s.split(",") if x]


def restaurants() -> dict[str, Restaurant]:
    return {
        slug: Restaurant(id=uid(slug), slug=slug, name=name, name_ar=ar, cuisine=cuisine,
                         description=f"{name} in Riyadh.", district="Riyadh", lat=lat, lng=lng,
                         geofence_m=150, is_active=True)
        for slug, (name, ar, cuisine, lat, lng) in RESTAURANTS.items()
    }


def menu_items() -> dict[tuple[str, str], MenuItem]:
    out = {}
    for r_slug, rows in MENUS.items():
        for slug, name, cat, price, veg, vegan, spice, ingr, allergens, family, tags in rows:
            out[(r_slug, slug)] = MenuItem(
                id=uid(f"{r_slug}/{slug}"), restaurant_id=uid(r_slug), slug=slug, name=name, name_ar=name,
                description=f"{name}.", category=cat, price=Decimal(price), is_vegetarian=veg, is_vegan=vegan,
                spice_level=spice, ingredients=_split(ingr), allergens=_split(allergens), dish_family=family,
                tags=_split(tags), is_available=True,
            )
    return out
