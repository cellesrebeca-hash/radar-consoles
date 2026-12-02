from . import kabum, mercadolivre, zoom

# Ordem de execução. A descoberta de produtos do Zoom roda 1x/dia (configurável).
ALL = {
    "kabum": kabum,
    "zoom": zoom,
    "mercadolivre": mercadolivre,
}
