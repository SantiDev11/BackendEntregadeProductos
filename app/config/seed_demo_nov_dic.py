# Datos de demostración del 4 de noviembre de 2026 a hoy: 10 productos (tipos) nuevos en cada bodega activa y de 20 a 24
# facturas por día, repartidas por igual entre todas esas bodegas y entre los 5 estados.
# Se ejecuta a mano con: python -m app.config.seed_demo_nov_dic   (sobre la base que ya tiene empresas, bodegas y clientes)
# Usa los mismos servicios de la API (validaciones, numeración por empresa, totales, CUFE y auditoría); solo se fijan las fechas.
# Se suma a lo que ya haya en la base. Si ya se corrió (la primera bodega ya tiene sus 10 productos), no hace nada.
import random
from collections import Counter
from datetime import date, datetime, time, timedelta
from unittest import mock

import app.modulos  # noqa: F401  (registra todos los modelos)
from app.config.database import SessionLocal
from app.config.seed_demo import _firma_png
from app.modulos.bodegas.models import Bodega
from app.modulos.empresas.models import Empresa
from app.modulos.facturas import services as facturas
from app.modulos.facturas.models import Orden, OrdenDetalle
from app.modulos.facturas.schemas import FacturaCreate, FirmaIn, RechazoIn
from app.modulos.roles.models import Rol
from app.modulos.tipos import services as tipos
from app.modulos.tipos.models import Tipo
from app.modulos.tipos.schemas import TipoCreate
from app.modulos.usuarios.models import Usuario

DESDE = date(2026, 11, 4)  # un mes hacia atrás desde hoy; hasta hoy (nunca con fecha futura)
POR_DIA = (20, 24)  # cuántas facturas se emiten cada día (al azar dentro del rango)
ESTADOS = ["emitida", "entregada", "firmada", "rechazada", "recibida"]

# 10 productos por bodega, según su nombre: [(nombre, unidad, precio, IVA %)]. El nombre es el del tipo y la descripción
# de la línea. Las bodegas que no estén aquí usan GENERICO
PRODUCTOS = {
    "Caribeña": [("Cerveza lager", "PACA", 62400, 19), ("Cerveza roja", "PACA", 18900, 19), ("Cerveza sin alcohol", "PACA", 15600, 19),
                 ("Malta", "PACA", 36000, 19), ("Refajo", "PACA", 27600, 19), ("Agua con gas", "PACA", 26400, 19),
                 ("Barril de cerveza", "UND", 285000, 19), ("Envases retornables", "UND", 18000, 0), ("Hielo", "BOLSA", 6500, 19),
                 ("Vaso plástico", "PAQUETE", 7800, 19)],
    "Bodega Andina Norte": [("Arroz blanco", "UND", 3200, 5), ("Arroz integral", "UND", 5600, 5), ("Aceite de girasol", "UND", 9800, 19),
                            ("Aceite de oliva", "UND", 24500, 19), ("Fríjol cargamanto", "UND", 8900, 5), ("Lenteja", "UND", 4200, 5),
                            ("Garbanzo", "UND", 4800, 5), ("Arveja seca", "UND", 3900, 5), ("Pasta spaghetti", "UND", 3600, 5),
                            ("Atún en aceite", "UND", 6900, 19)],
    "Bodega Andina Sur": [("Azúcar refinada", "UND", 11500, 5), ("Panela", "UND", 6200, 0), ("Café molido", "UND", 15900, 5),
                          ("Café en grano", "UND", 32000, 5), ("Harina de trigo", "UND", 3900, 5), ("Harina de maíz", "UND", 4300, 5),
                          ("Chocolate de mesa", "UND", 11800, 5), ("Avena en hojuelas", "UND", 4600, 5), ("Sal refinada", "UND", 2100, 0),
                          ("Galletas de soda", "PAQUETE", 7900, 19)],
    "Bodega Valle Cali": [("Leche entera", "UND", 3600, 0), ("Leche deslactosada", "UND", 4100, 0), ("Leche en polvo", "UND", 14800, 0),
                          ("Queso campesino", "UND", 11200, 0), ("Queso doble crema", "UND", 21500, 0), ("Queso mozzarella", "UND", 13900, 0),
                          ("Yogur de fresa", "UND", 7900, 19), ("Yogur griego", "UND", 8900, 19), ("Crema de leche", "UND", 3800, 19),
                          ("Bebida láctea con cereal", "PAQUETE", 9600, 19)],
    "Bodega Valle Palmira": [("Mantequilla con sal", "UND", 7400, 19), ("Mantequilla sin sal", "UND", 13900, 19), ("Kumis natural", "UND", 6800, 19),
                             ("Kumis con fresa", "UND", 2100, 19), ("Arequipe", "UND", 5200, 19), ("Dulce de leche", "UND", 9600, 19),
                             ("Cuajada", "UND", 8700, 0), ("Suero costeño", "UND", 7200, 19), ("Leche condensada", "UND", 8400, 19),
                             ("Postre de natas", "UND", 6900, 19)],
    "Bodega Guayabal": [("Tornillo drywall", "CAJA", 8900, 19), ("Chazo plástico", "CAJA", 4500, 19), ("Vinilo blanco", "GAL", 62000, 19),
                        ("Esmalte sintético negro", "UND", 21500, 19), ("Martillo de uña", "UND", 28900, 19), ("Juego de destornilladores", "UND", 34500, 19),
                        ("Cinta métrica", "UND", 15900, 19), ("Brocha", "UND", 7800, 19), ("Lija de agua", "UND", 1600, 19),
                        ("Silicona transparente", "UND", 12900, 19)],
    "Bodega Itagüí": [("Cable THHN", "ROLLO", 189000, 19), ("Toma doble con polo a tierra", "UND", 7800, 19), ("Bombillo LED", "UND", 6500, 19),
                      ("Panel LED", "UND", 78000, 19), ("Tubo PVC presión", "UND", 14200, 19), ("Codo PVC", "UND", 900, 19),
                      ("Interruptor sencillo", "UND", 5900, 19), ("Breaker monopolar", "UND", 17500, 19), ("Cinta aislante", "UND", 3900, 19),
                      ("Extensión eléctrica", "UND", 24900, 19)],
    "Bodega Centroabastos": [("Mango tommy", "KG", 4800, 0), ("Piña oro miel", "UND", 5200, 0), ("Tomate chonto", "KG", 3600, 0),
                             ("Cebolla cabezona", "KG", 3100, 0), ("Papa pastusa", "BULTO", 95000, 0), ("Yuca", "KG", 2400, 0),
                             ("Plátano hartón", "KG", 3300, 0), ("Banano criollo", "KG", 2600, 0), ("Aguacate hass", "KG", 9800, 0),
                             ("Papaya maradol", "KG", 3400, 0)],
    "Bodega Floridablanca": [("Naranja valencia", "KG", 2900, 0), ("Limón tahití", "KG", 4200, 0), ("Mandarina oneco", "KG", 5600, 0),
                             ("Lechuga crespa", "UND", 2500, 0), ("Zanahoria", "KG", 2700, 0), ("Pimentón rojo", "KG", 6800, 0),
                             ("Arveja verde", "KG", 9800, 0), ("Mazorca tierna", "UND", 1500, 0), ("Cilantro", "UND", 1200, 0),
                             ("Brócoli", "KG", 7400, 0)],
    "Bodega Vía 40": [("Gaseosa cola", "PACA", 38500, 19), ("Gaseosa naranja", "PACA", 31200, 19), ("Agua sin gas", "PACA", 22800, 19),
                      ("Botellón de agua", "UND", 12500, 19), ("Jugo de mango", "UND", 5400, 19), ("Jugo de lulo", "PACA", 9900, 19),
                      ("Gaseosa limón", "PACA", 29400, 19), ("Agua saborizada", "PACA", 21600, 19), ("Jugo de naranja", "UND", 6200, 19),
                      ("Soda", "PACA", 18000, 19)],
    "Bodega Soledad": [("Bebida energizante", "PACA", 52800, 19), ("Bebida hidratante", "PACA", 34200, 19), ("Té helado de limón", "PACA", 26400, 19),
                       ("Té verde", "UND", 4900, 19), ("Bebida energizante sin azúcar", "UND", 5900, 19), ("Hidratante en polvo", "CAJA", 15500, 19),
                       ("Té de durazno", "UND", 6400, 19), ("Agua de coco", "UND", 4800, 19), ("Bebida de avena", "UND", 5600, 19),
                       ("Café frío", "UND", 4500, 19)],
    "Bodega Centro Pereira": [("Cuaderno cosido", "UND", 4200, 19), ("Cuaderno argollado", "UND", 13900, 19), ("Lápiz grafito", "CAJA", 7800, 19),
                              ("Bolígrafo negro", "CAJA", 9600, 19), ("Papel carta", "RESMA", 21500, 19), ("Cartulina blanca", "UND", 1100, 19),
                              ("Borrador de nata", "CAJA", 6000, 19), ("Sacapuntas metálico", "CAJA", 7200, 19), ("Marcador permanente", "CAJA", 18000, 19),
                              ("Corrector líquido", "CAJA", 19200, 19)],
    "Bodega Dosquebradas": [("Grapadora", "UND", 18900, 19), ("Ganchos legajadores", "CAJA", 6300, 19), ("Colores", "CAJA", 15800, 19),
                            ("Témperas", "CAJA", 8900, 19), ("Carpeta de cartón", "UND", 900, 19), ("Archivador AZ", "UND", 11500, 19),
                            ("Pegante en barra", "UND", 4600, 19), ("Tijeras escolares", "UND", 3900, 19), ("Notas adhesivas", "UND", 3500, 19),
                            ("Clips mariposa", "CAJA", 4200, 19)],
    "Frigorífico Villavicencio": [("Lomo fino de res", "KG", 42000, 0), ("Carne molida de res", "KG", 21500, 0), ("Costilla de cerdo", "KG", 19800, 0),
                                  ("Lomo de cerdo", "KG", 23500, 0), ("Pechuga de pollo", "KG", 16900, 0), ("Pollo entero", "KG", 10900, 0),
                                  ("Punta de anca", "KG", 38900, 0), ("Sobrebarriga", "KG", 24500, 0), ("Muslos de pollo", "KG", 12900, 0),
                                  ("Tocino de cerdo", "KG", 17800, 0)],
    "Frigorífico Acacías": [("Salchicha tipo americano", "UND", 9800, 19), ("Chorizo santarrosano", "UND", 14500, 19), ("Hamburguesa de res", "UND", 15600, 19),
                            ("Nuggets de pollo", "UND", 22900, 19), ("Huevo AA", "BANDEJA", 16500, 0), ("Jamón de cerdo", "UND", 8900, 19),
                            ("Mortadela", "UND", 7600, 19), ("Butifarra", "UND", 12800, 19), ("Papa a la francesa", "UND", 9900, 19),
                            ("Alitas de pollo apanadas", "UND", 24800, 19)],
    "Bodega Pasto Centro": [("Crema dental", "UND", 6900, 19), ("Jabón antibacterial", "UND", 8500, 19), ("Gasa estéril", "CAJA", 18200, 0),
                            ("Alcohol antiséptico", "UND", 9800, 19), ("Pañales", "PAQUETE", 39900, 19), ("Toallitas húmedas", "PAQUETE", 9500, 19),
                            ("Champú", "UND", 15900, 19), ("Desodorante", "UND", 11500, 19), ("Curitas", "CAJA", 12400, 0),
                            ("Acetaminofén", "CAJA", 9600, 0)],
    "Bodega Ipiales": [("Detergente en polvo", "UND", 21800, 19), ("Blanqueador", "UND", 7200, 19), ("Tapabocas", "CAJA", 12500, 0),
                       ("Guantes de nitrilo", "CAJA", 29800, 19), ("Vitamina C", "FRASCO", 24900, 19), ("Lavaloza", "UND", 5900, 19),
                       ("Limpiador multiusos", "UND", 6800, 19), ("Suavizante de ropa", "UND", 9400, 19), ("Papel higiénico", "PAQUETE", 18900, 19),
                       ("Bolsas de basura", "PAQUETE", 6200, 19)],
}
GENERICO = [("Caja de cartón", "UND", 2800, 19), ("Cinta de embalaje", "UND", 4500, 19), ("Estiba de madera", "UND", 32000, 19),
            ("Película stretch", "ROLLO", 38000, 19), ("Etiqueta adhesiva", "ROLLO", 15000, 19), ("Bolsa plástica industrial", "PAQUETE", 21000, 19),
            ("Zuncho plástico", "ROLLO", 54000, 19), ("Guantes de carga", "UND", 6500, 19), ("Esquinero de cartón", "PAQUETE", 26000, 19),
            ("Marcador industrial", "CAJA", 16800, 19)]

OBSERVACIONES = [
    "Entregar en portería, horario de 8 a. m. a 12 m.", "Llamar al cliente media hora antes de llegar.",
    "Pedido semanal. Descargar por la entrada lateral.", "Cliente pide factura física además de la electrónica.",
    "Pago contra entrega.", None, "Verificar cantidades con quien recibe antes de firmar.", None, None,
]
MOTIVOS_RECHAZO = [
    "Producto llegó en mal estado: empaques rotos y humedad en las cajas",
    "Llegaron menos unidades de las que se pidieron en la orden de compra",
    "Los precios no coinciden con la cotización aprobada por el cliente",
    "La mercancía venía con fecha de vencimiento muy cercana, menos de 5 días",
    "Se entregó un producto diferente al solicitado en el pedido",
    "El pedido llegó fuera del horario acordado y no había quien recibiera",
]


def _fechas_de_emision(azar: random.Random, ahora: datetime) -> list[datetime]:
    """De 20 a 24 fechas por día, entre las 7 a. m. y las 6 p. m., desde DESDE hasta hoy (hoy, solo hasta hace un rato)."""
    fechas, dia = [], DESDE
    while dia <= ahora.date():
        inicio, fin = datetime.combine(dia, time(7)), min(datetime.combine(dia, time(18)), ahora - timedelta(minutes=20))
        if fin <= inicio:  # hoy, muy temprano: desde la medianoche
            inicio = datetime.combine(dia, time(0, 5))
        segundos = int((fin - inicio).total_seconds())
        fechas += sorted(inicio + timedelta(seconds=azar.randrange(segundos)) for _ in range(azar.randint(*POR_DIA)))
        dia += timedelta(days=1)
    return fechas


def _pasos(emision: datetime, ahora: datetime) -> list[datetime]:
    """Fechas de crear, entregar, responder y recibir. Si no alcanzan antes de ahora (las más recientes), se acortan."""
    desfases = [timedelta(0), timedelta(hours=3), timedelta(days=1, hours=4), timedelta(days=2, hours=2)]
    margen = ahora - timedelta(minutes=5) - emision
    if desfases[-1] > margen:
        desfases = [d * (margen / desfases[-1]) for d in desfases]
    return [(emision + d).replace(microsecond=0) for d in desfases]


def _emisor(db, bodega: Bodega, admin: Usuario) -> Usuario:
    """Quién emite las facturas de la bodega: su bodeguero; si no tiene, el usuario de su empresa; si no, el admin."""
    if bodega.bodeguero is not None and bodega.bodeguero.estado:
        return bodega.bodeguero
    empresa = db.query(Usuario).join(Usuario.rol).filter(
        Usuario.empresa_id == bodega.empresa_id, Rol.nombre == "empresa", Usuario.estado.is_(True)).first()
    return empresa or admin


def main():
    db = SessionLocal()
    try:
        admin = db.query(Usuario).filter(Usuario.correo == "admin@entrega.com").one()
        # Bodegas activas de empresas activas
        lista = (db.query(Bodega).join(Bodega.empresa).filter(Bodega.estado.is_(True), Empresa.estado == "activa")
                 .order_by(Bodega.id).all())
        clientes = [u.id for u in db.query(Usuario).join(Usuario.rol).filter(Rol.nombre == "cliente", Usuario.estado.is_(True))
                    .order_by(Usuario.id)]
        if not lista or not clientes:
            print("Faltan bodegas activas o clientes activos: no se hizo nada.")
            return
        primera = PRODUCTOS.get(lista[0].nombre, GENERICO)[0][0]
        if db.query(Tipo).filter(Tipo.bodega_id == lista[0].id, Tipo.nombre == primera).first():
            print("Los datos de demostración de noviembre a diciembre ya existen: no se hizo nada.")
            return
        azar = random.Random(2611)  # siempre las mismas cantidades y productos

        # 10 productos (tipos) nuevos por bodega, creados el 3 de noviembre, antes de sus facturas
        bodegas_info = []  # (bodega, emisor, [(tipo_id, nombre, unidad, precio, iva)])
        for bodega in lista:
            productos = []
            for nombre, unidad, precio, iva in PRODUCTOS.get(bodega.nombre, GENERICO):
                tipo = tipos.crear_tipo(TipoCreate(nombre=nombre, bodega_id=bodega.id), db, admin)
                productos.append((tipo.id, nombre, unidad, precio, iva))
            db.query(Tipo).filter(Tipo.id.in_([p[0] for p in productos])).update(
                {Tipo.creado_en: datetime(2026, 11, 3, 9, 0)}, synchronize_session=False)
            db.commit()
            emisor = _emisor(db, bodega, admin)
            bodegas_info.append((bodega, emisor, productos))
            print(f"[bodega]  {bodega.nombre} (id {bodega.id}): 10 productos; emite {emisor.nombre} ({emisor.rol.nombre})")

        # Facturas: en orden de fecha (así la numeración de cada empresa sigue las fechas), las bodegas por turnos y los
        # estados también por turnos, corridos un puesto en cada vuelta para que cada bodega tenga de todos los estados
        firma = _firma_png()
        ahora = datetime.now().replace(microsecond=0)
        n = len(bodegas_info)
        por_estado, por_dia, por_bodega = Counter(), Counter(), Counter()
        for i, emision in enumerate(_fechas_de_emision(azar, ahora)):
            bodega, emisor, productos = bodegas_info[i % n]
            estado = ESTADOS[(i + i // n) % len(ESTADOS)]
            cliente = clientes[azar.randrange(len(clientes))]

            lineas = []
            for tipo_id, nombre, unidad, precio, iva in azar.sample(productos, k=azar.randint(1, 4)):
                lineas.append({"tipo_id": tipo_id, "descripcion": nombre, "unidad_medida": unidad,
                               "cantidad": azar.choice([2, 4, 5, 6, 8, 10, 12, 15, 20, 24, 30]), "precio_unitario": precio,
                               "descuento_porcentaje": azar.choice([0, 0, 0, 3, 5]), "iva_porcentaje": iva})
            credito = azar.random() < 0.35
            datos = FacturaCreate(
                cliente_id=cliente, bodega_id=bodega.id, forma_pago="credito" if credito else "contado",
                medio_pago="transferencia" if credito else azar.choice(["efectivo", "tarjeta", "transferencia"]),
                fecha_vencimiento=(emision + timedelta(days=30)).date() if credito else None,
                observaciones=azar.choice(OBSERVACIONES), detalle=lineas)

            pasos = iter(_pasos(emision, ahora))
            with mock.patch.object(facturas, "ahora", lambda: next(pasos)):
                fid = facturas.crear_factura(datos, db, emisor)["id"]
                if estado != "emitida":
                    facturas.entregar_factura(fid, db, emisor)
                if estado in ("firmada", "recibida"):
                    facturas.aceptar_factura(FirmaIn(firma=firma), fid, db, db.get(Usuario, cliente))
                if estado == "rechazada":
                    motivo = MOTIVOS_RECHAZO[por_estado["rechazada"] % len(MOTIVOS_RECHAZO)]
                    facturas.rechazar_factura(RechazoIn(motivo_rechazo=motivo), fid, db, db.get(Usuario, cliente))
                if estado == "recibida":
                    facturas.recibir_factura(fid, db, emisor)
            # La auditoría de la factura y sus líneas, con la misma fecha de emisión
            db.query(Orden).filter(Orden.id == fid).update({Orden.creado_en: emision})
            db.query(OrdenDetalle).filter(OrdenDetalle.orden_id == fid).update({OrdenDetalle.creado_en: emision})
            db.commit()
            por_estado[estado] += 1
            por_bodega[bodega.nombre] += 1
            por_dia[emision.date()] += 1

        for dia, cantidad in sorted(por_dia.items()):
            print(f"[día]     {dia}: {cantidad} facturas")
        for nombre, cantidad in por_bodega.items():
            print(f"[bodega]  {nombre}: {cantidad} facturas")
        print(f"Listo. {sum(por_estado.values())} facturas. Por estado: {dict(por_estado)}")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
