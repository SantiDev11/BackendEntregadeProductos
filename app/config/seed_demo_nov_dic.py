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
    "Caribeña": [("Cerveza lager lata 330 ml pacas x24", "PACA", 62400, 19), ("Cerveza roja botella 330 ml x6", "PACA", 18900, 19),
                 ("Cerveza sin alcohol lata 330 ml x6", "PACA", 15600, 19), ("Malta botella 250 ml pacas x24", "PACA", 36000, 19),
                 ("Refajo lata 330 ml pacas x12", "PACA", 27600, 19), ("Agua con gas 600 ml pacas x24", "PACA", 26400, 19),
                 ("Barril de cerveza 30 L", "UND", 285000, 19), ("Canasta de envases retornables x30", "UND", 18000, 0),
                 ("Hielo en bolsa 5 kg", "BOLSA", 6500, 19), ("Vaso plástico 12 oz x50", "PAQUETE", 7800, 19)],
    "Bodega Andina Norte": [("Arroz blanco premium 500 g", "UND", 3200, 5), ("Arroz integral 1 kg", "UND", 5600, 5),
                            ("Aceite de girasol 1 L", "UND", 9800, 19), ("Aceite de oliva extra virgen 500 ml", "UND", 24500, 19),
                            ("Fríjol cargamanto 1 kg", "UND", 8900, 5), ("Lenteja 500 g", "UND", 4200, 5),
                            ("Garbanzo 500 g", "UND", 4800, 5), ("Arveja seca 500 g", "UND", 3900, 5),
                            ("Pasta spaghetti 500 g", "UND", 3600, 5), ("Atún en aceite lata 170 g", "UND", 6900, 19)],
    "Bodega Andina Sur": [("Azúcar refinada 2,5 kg", "UND", 11500, 5), ("Panela pulverizada 1 kg", "UND", 6200, 0),
                          ("Café molido tradicional 500 g", "UND", 15900, 5), ("Café tostado en grano 1 kg", "UND", 32000, 5),
                          ("Harina de trigo 1 kg", "UND", 3900, 5), ("Harina de maíz precocida 1 kg", "UND", 4300, 5),
                          ("Chocolate de mesa 500 g", "UND", 11800, 5), ("Avena en hojuelas 500 g", "UND", 4600, 5),
                          ("Sal refinada 1 kg", "UND", 2100, 0), ("Galletas de soda x12 paquetes", "PAQUETE", 7900, 19)],
    "Bodega Valle Cali": [("Leche entera 1 L bolsa", "UND", 3600, 0), ("Leche deslactosada 1 L", "UND", 4100, 0),
                          ("Leche en polvo 400 g", "UND", 14800, 0), ("Queso campesino 500 g", "UND", 11200, 0),
                          ("Queso doble crema 1 kg", "UND", 21500, 0), ("Queso mozzarella tajado 400 g", "UND", 13900, 0),
                          ("Yogur de fresa 1 L", "UND", 7900, 19), ("Yogur griego natural 500 g", "UND", 8900, 19),
                          ("Crema de leche 200 ml", "UND", 3800, 19), ("Bebida láctea con cereal 200 ml x6", "PAQUETE", 9600, 19)],
    "Bodega Valle Palmira": [("Mantequilla con sal 250 g", "UND", 7400, 19), ("Mantequilla sin sal 500 g", "UND", 13900, 19),
                             ("Kumis natural 1 L", "UND", 6800, 19), ("Kumis con fresa 200 ml", "UND", 2100, 19),
                             ("Arequipe 250 g", "UND", 5200, 19), ("Arequipe 500 g", "UND", 9600, 19),
                             ("Cuajada fresca 500 g", "UND", 8700, 0), ("Suero costeño 500 g", "UND", 7200, 19),
                             ("Leche condensada 395 g", "UND", 8400, 19), ("Postre de natas 250 g", "UND", 6900, 19)],
    "Bodega Guayabal": [("Tornillo drywall 6x1\" caja x100", "CAJA", 8900, 19), ("Chazo plástico 1/4\" x50", "CAJA", 4500, 19),
                        ("Vinilo blanco tipo 1 galón", "GAL", 62000, 19), ("Esmalte sintético negro 1/4", "UND", 21500, 19),
                        ("Martillo de uña 16 oz", "UND", 28900, 19), ("Juego de destornilladores x6", "UND", 34500, 19),
                        ("Cinta métrica 5 m", "UND", 15900, 19), ("Brocha de 3\"", "UND", 7800, 19),
                        ("Lija de agua No. 150", "UND", 1600, 19), ("Silicona transparente 280 ml", "UND", 12900, 19)],
    "Bodega Itagüí": [("Cable THHN #12 rollo 100 m", "ROLLO", 189000, 19), ("Toma doble con polo a tierra", "UND", 7800, 19),
                      ("Bombillo LED 9 W luz blanca", "UND", 6500, 19), ("Panel LED 60x60 40 W", "UND", 78000, 19),
                      ("Tubo PVC presión 1/2\" x 6 m", "UND", 14200, 19), ("Codo PVC 1/2\" x 90°", "UND", 900, 19),
                      ("Interruptor sencillo", "UND", 5900, 19), ("Breaker monopolar 20 A", "UND", 17500, 19),
                      ("Cinta aislante negra 20 m", "UND", 3900, 19), ("Extensión eléctrica 5 m", "UND", 24900, 19)],
    "Bodega Centroabastos": [("Mango tommy", "KG", 4800, 0), ("Piña oro miel", "UND", 5200, 0), ("Tomate chonto", "KG", 3600, 0),
                             ("Cebolla cabezona blanca", "KG", 3100, 0), ("Papa pastusa bulto 50 kg", "BULTO", 95000, 0),
                             ("Yuca", "KG", 2400, 0), ("Plátano hartón", "KG", 3300, 0), ("Banano criollo", "KG", 2600, 0),
                             ("Aguacate hass", "KG", 9800, 0), ("Papaya maradol", "KG", 3400, 0)],
    "Bodega Floridablanca": [("Naranja valencia", "KG", 2900, 0), ("Limón tahití", "KG", 4200, 0), ("Mandarina oneco", "KG", 5600, 0),
                             ("Lechuga crespa", "UND", 2500, 0), ("Zanahoria", "KG", 2700, 0), ("Pimentón rojo", "KG", 6800, 0),
                             ("Arveja verde desgranada", "KG", 9800, 0), ("Mazorca tierna", "UND", 1500, 0),
                             ("Cilantro atado", "UND", 1200, 0), ("Brócoli", "KG", 7400, 0)],
    "Bodega Vía 40": [("Gaseosa cola 1,5 L pacas x12", "PACA", 38500, 19), ("Gaseosa naranja 400 ml pacas x24", "PACA", 31200, 19),
                      ("Agua sin gas 600 ml pacas x24", "PACA", 22800, 19), ("Botellón de agua 20 L", "UND", 12500, 19),
                      ("Jugo de mango 1 L", "UND", 5400, 19), ("Jugo de lulo 250 ml pacas x6", "PACA", 9900, 19),
                      ("Gaseosa limón 2,5 L pacas x6", "PACA", 29400, 19), ("Agua saborizada 600 ml pacas x12", "PACA", 21600, 19),
                      ("Jugo de naranja 1 L", "UND", 6200, 19), ("Soda 300 ml pacas x12", "PACA", 18000, 19)],
    "Bodega Soledad": [("Bebida energizante 250 ml pacas x24", "PACA", 52800, 19), ("Bebida hidratante 500 ml pacas x12", "PACA", 34200, 19),
                       ("Té helado de limón 400 ml pacas x12", "PACA", 26400, 19), ("Té verde 1 L", "UND", 4900, 19),
                       ("Bebida energizante 473 ml lata", "UND", 5900, 19), ("Bebida hidratante en polvo x10 sobres", "CAJA", 15500, 19),
                       ("Té de durazno 1,5 L", "UND", 6400, 19), ("Agua de coco 330 ml", "UND", 4800, 19),
                       ("Bebida de avena 1 L", "UND", 5600, 19), ("Café frío en lata 240 ml", "UND", 4500, 19)],
    "Bodega Centro Pereira": [("Cuaderno cosido 100 hojas cuadriculado", "UND", 4200, 19), ("Cuaderno argollado 5 materias", "UND", 13900, 19),
                              ("Lápiz grafito No. 2 caja x12", "CAJA", 7800, 19), ("Bolígrafo negro caja x12", "CAJA", 9600, 19),
                              ("Resma papel carta 75 g", "RESMA", 21500, 19), ("Cartulina blanca pliego", "UND", 1100, 19),
                              ("Borrador de nata x12", "CAJA", 6000, 19), ("Sacapuntas metálico x12", "CAJA", 7200, 19),
                              ("Marcador permanente negro x12", "CAJA", 18000, 19), ("Corrector líquido x12", "CAJA", 19200, 19)],
    "Bodega Dosquebradas": [("Grapadora metálica estándar", "UND", 18900, 19), ("Caja de ganchos legajadores x20", "CAJA", 6300, 19),
                            ("Colores x24 largos", "CAJA", 15800, 19), ("Témperas x6 colores", "CAJA", 8900, 19),
                            ("Carpeta de cartón tamaño oficio", "UND", 900, 19), ("Archivador AZ tamaño oficio", "UND", 11500, 19),
                            ("Pegante en barra 40 g", "UND", 4600, 19), ("Tijeras escolares", "UND", 3900, 19),
                            ("Notas adhesivas 3x3 x100", "UND", 3500, 19), ("Clips mariposa caja x50", "CAJA", 4200, 19)],
    "Frigorífico Villavicencio": [("Lomo fino de res", "KG", 42000, 0), ("Carne molida de res", "KG", 21500, 0),
                                  ("Costilla de cerdo", "KG", 19800, 0), ("Lomo de cerdo", "KG", 23500, 0),
                                  ("Pechuga de pollo", "KG", 16900, 0), ("Pollo entero", "KG", 10900, 0),
                                  ("Punta de anca", "KG", 38900, 0), ("Sobrebarriga", "KG", 24500, 0),
                                  ("Muslos de pollo", "KG", 12900, 0), ("Tocino de cerdo", "KG", 17800, 0)],
    "Frigorífico Acacías": [("Salchicha tipo americano x500 g", "UND", 9800, 19), ("Chorizo santarrosano x10", "UND", 14500, 19),
                            ("Hamburguesa de res x6", "UND", 15600, 19), ("Nuggets de pollo 1 kg", "UND", 22900, 19),
                            ("Huevo AA bandeja x30", "BANDEJA", 16500, 0), ("Jamón de cerdo tajado 250 g", "UND", 8900, 19),
                            ("Mortadela 500 g", "UND", 7600, 19), ("Butifarra x10", "UND", 12800, 19),
                            ("Papa a la francesa congelada 1 kg", "UND", 9900, 19), ("Alitas de pollo apanadas 1 kg", "UND", 24800, 19)],
    "Bodega Pasto Centro": [("Crema dental 100 ml", "UND", 6900, 19), ("Jabón antibacterial x3", "UND", 8500, 19),
                            ("Gasa estéril 10x10 x100", "CAJA", 18200, 0), ("Alcohol antiséptico 700 ml", "UND", 9800, 19),
                            ("Pañales etapa 3 x30", "PAQUETE", 39900, 19), ("Toallitas húmedas x100", "PAQUETE", 9500, 19),
                            ("Champú 400 ml", "UND", 15900, 19), ("Desodorante en barra 50 g", "UND", 11500, 19),
                            ("Curitas caja x100", "CAJA", 12400, 0), ("Acetaminofén 500 mg x100", "CAJA", 9600, 0)],
    "Bodega Ipiales": [("Detergente en polvo 2 kg", "UND", 21800, 19), ("Blanqueador 2 L", "UND", 7200, 19),
                       ("Tapabocas desechable caja x50", "CAJA", 12500, 0), ("Guantes de nitrilo caja x100", "CAJA", 29800, 19),
                       ("Vitamina C 500 mg x100", "FRASCO", 24900, 19), ("Lavaloza en crema 500 g", "UND", 5900, 19),
                       ("Limpiador multiusos 1 L", "UND", 6800, 19), ("Suavizante de ropa 1 L", "UND", 9400, 19),
                       ("Papel higiénico x12 rollos", "PAQUETE", 18900, 19), ("Bolsas de basura x30", "PAQUETE", 6200, 19)],
}
GENERICO = [("Caja de cartón corrugado mediana", "UND", 2800, 19), ("Cinta de embalaje transparente", "UND", 4500, 19),
            ("Estiba de madera estándar", "UND", 32000, 19), ("Película stretch rollo 18\"", "ROLLO", 38000, 19),
            ("Etiqueta adhesiva rollo x500", "ROLLO", 15000, 19), ("Bolsa plástica industrial x100", "PAQUETE", 21000, 19),
            ("Zuncho plástico rollo 1000 m", "ROLLO", 54000, 19), ("Guante de carga par", "UND", 6500, 19),
            ("Esquinero de cartón x50", "PAQUETE", 26000, 19), ("Marcador industrial x12", "CAJA", 16800, 19)]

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
