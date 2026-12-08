from dataclasses import dataclass


@dataclass(frozen=True)
class Book:
    id: str
    title: str
    author: str
    price_uah: int
    cover: str


# The storefront renders this list, and checkout prices orders from it so a
# browser cannot change what the shop reports to Parcel Routing.
BOOKS = (
    Book("lisova-pisnia", "Лісова пісня", "Леся Українка", 280, "green"),
    Book("misto", "Місто", "Валер’ян Підмогильний", 320, "blue"),
    Book("tini", "Тіні забутих предків", "Михайло Коцюбинський", 260, "plum"),
    Book("tyhrolovy", "Тигролови", "Іван Багряний", 350, "amber"),
    Book("kaidasheva", "Кайдашева сім’я", "Іван Нечуй-Левицький", 245, "rust"),
    Book("zakhar-berkut", "Захар Беркут", "Іван Франко", 290, "blue"),
    Book("marusia-churai", "Маруся Чурай", "Ліна Костенко", 380, "plum"),
    Book("zemlia", "Земля", "Ольга Кобилянська", 310, "green"),
    Book("eneida", "Енеїда", "Іван Котляревський", 330, "rust"),
    Book("kobzar", "Кобзар", "Тарас Шевченко", 360, "amber"),
)
BOOKS_BY_ID = {book.id: book for book in BOOKS}
