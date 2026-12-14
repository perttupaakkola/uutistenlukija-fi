"""Plain canonical links for dated local answers, independent of the arrival URL."""
from html import escape


def bookmark(url, label):
    return (f'<p><a href="{escape(url)}">{escape(label)}</a> · '
            '<a href="/rss.xml">Uutisten RSS-syöte</a><br>'
            'Kun jaat linkin, mainitse Uutistenlukija ja tietojen päiväys.</p>')
