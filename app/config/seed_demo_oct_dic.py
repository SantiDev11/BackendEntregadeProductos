# Datos de demostración de octubre a diciembre de 2026: 6 empresas, 12 bodegueros (2 por empresa), 12 bodegas (2 por empresa,
# una por bodeguero, con sus tipos), 10 clientes y 30 facturas repartidas por igual en los 5 estados (6 de cada uno).
# Se ejecuta a mano con: python -m app.config.seed_demo_oct_dic   (antes hay que haber corrido python -m app.config.seed)
# Usa los mismos servicios de la API (validaciones, numeración por empresa, totales, CUFE y auditoría); solo se fijan las fechas.
# Se suma a lo que ya haya en la base. Si ya existe alguna de estas empresas, no hace nada.
import random
from datetime import date, datetime, timedelta
from unittest import mock

import app.modulos  # noqa: F401  (registra todos los modelos)
from app.config.database import SessionLocal
from app.config.seed_demo import DEMO_CLAVE, _firma_png
from app.modulos.bodegas import services as bodegas
from app.modulos.bodegas.schemas import BodegaCreate
from app.modulos.empresas import services as empresas
from app.modulos.empresas.models import Empresa
from app.modulos.empresas.schemas import EmpresaCreate
from app.modulos.facturas import services as facturas
from app.modulos.facturas.models import Orden
from app.modulos.facturas.schemas import FacturaCreate, FirmaIn, RechazoIn
from app.modulos.roles.models import Rol
from app.modulos.tipos import services as tipos
from app.modulos.tipos.schemas import TipoCreate
from app.modulos.usuarios import services as usuarios
from app.modulos.usuarios.models import Usuario
from app.modulos.usuarios.schemas import UsuarioCreate

DOMINIO = "demo-oct-dic.com"
DESDE = datetime(2026, 10, 1)
# Cuántas facturas se emiten en cada mes (suman 30). Diciembre solo hasta hoy: no se crean facturas con fecha futura
POR_MES = {(2026, 10): 12, (2026, 11): 12, (2026, 12): 6}
# En cada bloque de 5 facturas seguidas hay una de cada estado: 6 de cada uno en total y de todos en cada mes
ESTADOS = ["recibida", "rechazada", "firmada", "entregada", "emitida"]


def _nit(base: str) -> str:
    """NIT con su dígito de verificación calculado como la DIAN."""
    pesos = [3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71]
    suma = sum(int(d) * p for d, p in zip(reversed(base), pesos))
    resto = suma % 11
    return f"{base}-{resto if resto < 2 else 11 - resto}"


# Cada empresa: datos, ciudad/departamento, y sus 2 bodegas con 3 tipos cada una.
# Cada tipo: [(descripción, unidad, precio, IVA %)]
EMPRESAS = [
    {
        "datos": {"razon_social": "Ferretería Los Andes S.A.S.", "nit": _nit("900612345"), "telefono": "6044481200",
                  "direccion": "Carrera 52 # 14-30, Medellín", "representante": "Gustavo Restrepo"},
        "ciudad": ("Medellín", "Antioquia"), "codigo": "FLA",
        "bodegas": [
            ("Bodega Guayabal", "Calle 10 Sur # 50-12", {
                "Tornillería": [("Tornillo drywall 6x1\" caja x100", "CAJA", 8900, 19), ("Chazo plástico 1/4\" x50", "CAJA", 4500, 19)],
                "Pinturas": [("Vinilo blanco tipo 1 galón", "GAL", 62000, 19), ("Esmalte sintético negro 1/4", "UND", 21500, 19)],
                "Herramientas": [("Martillo de uña 16 oz", "UND", 28900, 19), ("Juego de destornilladores x6", "UND", 34500, 19)],
            }),
            ("Bodega Itagüí", "Carrera 50A # 37-45, Itagüí", {
                "Eléctricos": [("Cable THHN #12 rollo 100 m", "ROLLO", 189000, 19), ("Toma doble con polo a tierra", "UND", 7800, 19)],
                "Iluminación": [("Bombillo LED 9 W luz blanca", "UND", 6500, 19), ("Panel LED 60x60 40 W", "UND", 78000, 19)],
                "Tubería": [("Tubo PVC presión 1/2\" x 6 m", "UND", 14200, 19), ("Codo PVC 1/2\" x 90°", "UND", 900, 19)],
            }),
        ],
    },
    {
        "datos": {"razon_social": "Frutas del Campo Santander S.A.S.", "nit": _nit("901723456"), "telefono": "6076349800",
                  "direccion": "Centroabastos, bodega 12, Bucaramanga", "representante": "Luz Marina Ardila"},
        "ciudad": ("Bucaramanga", "Santander"), "codigo": "FCS",
        "bodegas": [
            ("Bodega Centroabastos", "Kilómetro 4 vía Girón", {
                "Frutas": [("Mango tommy", "KG", 4800, 0), ("Piña oro miel", "UND", 5200, 0)],
                "Verduras": [("Tomate chonto", "KG", 3600, 0), ("Cebolla cabezona blanca", "KG", 3100, 0)],
                "Tubérculos": [("Papa pastusa bulto 50 kg", "BULTO", 95000, 0), ("Yuca", "KG", 2400, 0)],
            }),
            ("Bodega Floridablanca", "Autopista Floridablanca # 150-20", {
                "Cítricos": [("Naranja valencia", "KG", 2900, 0), ("Limón tahití", "KG", 4200, 0)],
                "Hortalizas": [("Lechuga crespa", "UND", 2500, 0), ("Zanahoria", "KG", 2700, 0)],
                "Granos frescos": [("Arveja verde desgranada", "KG", 9800, 0), ("Mazorca tierna", "UND", 1500, 0)],
            }),
        ],
    },
    {
        "datos": {"razon_social": "Bebidas del Caribe Ltda.", "nit": _nit("900834567"), "telefono": "6053856100",
                  "direccion": "Vía 40 # 73-290, Barranquilla", "representante": "Rafael Otero"},
        "ciudad": ("Barranquilla", "Atlántico"), "codigo": "BDC",
        "bodegas": [
            ("Bodega Vía 40", "Vía 40 # 79-110", {
                "Gaseosas": [("Gaseosa cola 1,5 L pacas x12", "PACA", 38500, 19), ("Gaseosa naranja 400 ml pacas x24", "PACA", 31200, 19)],
                "Agua": [("Agua sin gas 600 ml pacas x24", "PACA", 22800, 19), ("Botellón de agua 20 L", "UND", 12500, 19)],
                "Jugos": [("Jugo de mango 1 L", "UND", 5400, 19), ("Jugo de lulo 250 ml pacas x6", "PACA", 9900, 19)],
            }),
            ("Bodega Soledad", "Calle 30 # 25-60, Soledad", {
                "Energizantes": [("Bebida energizante 250 ml pacas x24", "PACA", 52800, 19)],
                "Hidratantes": [("Bebida hidratante 500 ml pacas x12", "PACA", 34200, 19)],
                "Tés": [("Té helado de limón 400 ml pacas x12", "PACA", 26400, 19), ("Té verde 1 L", "UND", 4900, 19)],
            }),
        ],
    },
    {
        "datos": {"razon_social": "Papelería Central del Eje S.A.S.", "nit": _nit("901945678"), "telefono": "6063356700",
                  "direccion": "Carrera 8 # 20-45, Pereira", "representante": "Natalia Giraldo"},
        "ciudad": ("Pereira", "Risaralda"), "codigo": "PCE",
        "bodegas": [
            ("Bodega Centro Pereira", "Calle 19 # 9-32", {
                "Cuadernos": [("Cuaderno cosido 100 hojas cuadriculado", "UND", 4200, 19), ("Cuaderno argollado 5 materias", "UND", 13900, 19)],
                "Escritura": [("Lápiz grafito No. 2 caja x12", "CAJA", 7800, 19), ("Bolígrafo negro caja x12", "CAJA", 9600, 19)],
                "Papel": [("Resma papel carta 75 g", "RESMA", 21500, 19), ("Cartulina blanca pliego", "UND", 1100, 19)],
            }),
            ("Bodega Dosquebradas", "Avenida Simón Bolívar # 45-18, Dosquebradas", {
                "Oficina": [("Grapadora metálica estándar", "UND", 18900, 19), ("Caja de ganchos legajadores x20", "CAJA", 6300, 19)],
                "Arte": [("Colores x24 largos", "CAJA", 15800, 19), ("Témperas x6 colores", "CAJA", 8900, 19)],
                "Archivo": [("Carpeta de cartón tamaño oficio", "UND", 900, 19), ("Archivador AZ tamaño oficio", "UND", 11500, 19)],
            }),
        ],
    },
    {
        "datos": {"razon_social": "Carnes La Pradera S.A.S.", "nit": _nit("900156789"), "telefono": "6086624300",
                  "direccion": "Kilómetro 5 vía Puerto López, Villavicencio", "representante": "Hernando Rey"},
        "ciudad": ("Villavicencio", "Meta"), "codigo": "CLP",
        "bodegas": [
            ("Frigorífico Villavicencio", "Kilómetro 5 vía Puerto López", {
                "Res": [("Lomo fino de res", "KG", 42000, 0), ("Carne molida de res", "KG", 21500, 0)],
                "Cerdo": [("Costilla de cerdo", "KG", 19800, 0), ("Lomo de cerdo", "KG", 23500, 0)],
                "Pollo": [("Pechuga de pollo", "KG", 16900, 0), ("Pollo entero", "KG", 10900, 0)],
            }),
            ("Frigorífico Acacías", "Calle 13 # 22-40, Acacías", {
                "Embutidos": [("Salchicha tipo americano x500 g", "UND", 9800, 19), ("Chorizo santarrosano x10", "UND", 14500, 19)],
                "Congelados": [("Hamburguesa de res x6", "UND", 15600, 19), ("Nuggets de pollo 1 kg", "UND", 22900, 19)],
                "Huevos": [("Huevo AA bandeja x30", "BANDEJA", 16500, 0)],
            }),
        ],
    },
    {
        "datos": {"razon_social": "Farmasur Distribuciones S.A.S.", "nit": _nit("901267890"), "telefono": "6027312500",
                  "direccion": "Calle 18 # 27-50, Pasto", "representante": "Adriana Benavides"},
        "ciudad": ("Pasto", "Nariño"), "codigo": "FMS",
        "bodegas": [
            ("Bodega Pasto Centro", "Carrera 27 # 16-80", {
                "Cuidado personal": [("Crema dental 100 ml", "UND", 6900, 19), ("Jabón antibacterial x3", "UND", 8500, 19)],
                "Primeros auxilios": [("Gasa estéril 10x10 x100", "CAJA", 18200, 0), ("Alcohol antiséptico 700 ml", "UND", 9800, 19)],
                "Bebé": [("Pañales etapa 3 x30", "PAQUETE", 39900, 19), ("Toallitas húmedas x100", "PAQUETE", 9500, 19)],
            }),
            ("Bodega Ipiales", "Avenida Panamericana # 6-120, Ipiales", {
                "Aseo hogar": [("Detergente en polvo 2 kg", "UND", 21800, 19), ("Blanqueador 2 L", "UND", 7200, 19)],
                "Protección": [("Tapabocas desechable caja x50", "CAJA", 12500, 0), ("Guantes de nitrilo caja x100", "CAJA", 29800, 19)],
                "Vitaminas": [("Vitamina C 500 mg x100", "FRASCO", 24900, 19)],
            }),
        ],
    },
]

# 2 bodegueros por empresa, en el mismo orden: (nombre, documento, teléfono)
BODEGUEROS = [
    ("Sebastián Ochoa", "1152200101", "3014410101"), ("Valentina Muñoz", "1152200102", "3014410102"),
    ("Camilo Pinzón", "1152200103", "3014410103"), ("Laura Quintero", "1152200104", "3014410104"),
    ("Andrés Barrios", "1152200105", "3014410105"), ("Yuliana Mendoza", "1152200106", "3014410106"),
    ("Mateo Cardona", "1152200107", "3014410107"), ("Sara Valencia", "1152200108", "3014410108"),
    ("Óscar Rincón", "1152200109", "3014410109"), ("Daniela Guzmán", "1152200110", "3014410110"),
    ("Felipe Erazo", "1152200111", "3014410111"), ("Carolina Rosero", "1152200112", "3014410112"),
]

# (nombre, tipo de documento, documento, teléfono, dirección, ciudad)
CLIENTES = [
    ("Juliana Cortés", "CC", "1152300201", "3104420201", "Calle 33 # 65-20", "Medellín"),
    ("Minimercado El Progreso", "NIT", "900777201", "6044420202", "Carrera 70 # 44-10", "Medellín"),
    ("Hernán Duarte", "CC", "1152300203", "3104420203", "Calle 56 # 31-15", "Bucaramanga"),
    ("Restaurante Sabor Llanero", "NIT", "900777204", "6086620204", "Carrera 30 # 38-50", "Villavicencio"),
    ("Kelly Johana Polo", "CC", "1152300205", "3004420205", "Calle 72 # 46-30", "Barranquilla"),
    ("Colegio San Martín", "NIT", "900777206", "6063320206", "Avenida 30 de Agosto # 40-12", "Pereira"),
    ("Pablo Ernesto Meza", "CE", "4512207", "3124420207", "Calle 20 # 25-41", "Pasto"),
    ("Tienda Doña Rosa", "CC", "1152300208", "3134420208", "Carrera 15 # 8-22", "Ipiales"),
    ("Hotel Brisas del Mar", "NIT", "900777209", "6053320209", "Carrera 1 # 6-40", "Santa Marta"),
    ("Ingrid Vargas", "CC", "1152300210", "3144420210", "Calle 45 # 12-70", "Bogotá"),
]

OBSERVACIONES = [
    "Entregar en portería, horario de 8 a. m. a 12 m.", "Llamar al cliente media hora antes de llegar.",
    "Pedido semanal. Descargar por la entrada lateral.", "Cliente pide factura física además de la electrónica.",
    "Pago contra entrega.", None, "Verificar cantidades con quien recibe antes de firmar.", None,
]
MOTIVOS_RECHAZO = [
    "Producto llegó en mal estado: empaques rotos y humedad en las cajas",
    "Llegaron menos unidades de las que se pidieron en la orden de compra",
    "Los precios no coinciden con la cotización aprobada por el cliente",
    "La mercancía venía con fecha de vencimiento muy cercana, menos de 5 días",
    "Se entregó un producto diferente al solicitado en el pedido",
    "El pedido llegó fuera del horario acordado y no había quien recibiera",
]


def _fechas_de_emision(ahora: datetime) -> list[datetime]:
    """30 fechas de emisión, de la más antigua a la más reciente, repartidas parejo dentro de cada mes."""
    fechas = []
    for (anio, mes), cantidad in POR_MES.items():
        inicio = datetime(anio, mes, 1, 8)
        fin = datetime(anio + (mes == 12), mes % 12 + 1, 1) - timedelta(days=1)
        fin = min(fin.replace(hour=17), ahora - timedelta(hours=8))  # diciembre: hasta hoy, con tiempo para el flujo
        paso = (fin - inicio) / cantidad
        for i in range(cantidad):
            f = inicio + paso * i + timedelta(minutes=37 * i % 50)
            f = f.replace(hour=8 + (f.hour % 9), second=0, microsecond=0)
            fechas.append(min(f, ahora - timedelta(hours=1)))  # nunca en el futuro
    return sorted(fechas)


def _pasos(emision: datetime, ahora: datetime) -> list[datetime]:
    """Fechas de crear, entregar, responder y recibir. Si no alcanzan antes de hoy (las de diciembre), se acortan."""
    desfases = [timedelta(0), timedelta(days=1, hours=2), timedelta(days=2, hours=5), timedelta(days=3, hours=1)]
    margen = ahora - timedelta(minutes=10) - emision
    if desfases[-1] > margen:
        desfases = [d * (margen / desfases[-1]) for d in desfases]
    return [(emision + d).replace(microsecond=0) for d in desfases]


def _rol(db, nombre) -> Rol:
    return db.query(Rol).filter(Rol.nombre == nombre).one()


def main():
    db = SessionLocal()
    try:
        nits = [e["datos"]["nit"].split("-")[0] for e in EMPRESAS]
        if db.query(Empresa).filter(Empresa.nit.in_(nits)).first():
            print("Los datos de demostración de octubre a diciembre ya existen: no se hizo nada.")
            return
        admin = db.query(Usuario).filter(Usuario.correo == "admin@entrega.com").one()
        rol_bodeguero, rol_cliente = _rol(db, "bodeguero").id, _rol(db, "cliente").id
        azar = random.Random(2026)  # siempre las mismas cantidades y productos

        # Empresas, cada una con sus 2 bodegueros y sus 2 bodegas (una por bodeguero) con sus tipos
        bodegueros_ids, bodegas_info = [], []  # bodegas_info[k] = (empresa, bodega_id, {tipo: (tipo_id, productos)})
        for e, empresa in enumerate(EMPRESAS):
            correo_empresa = f"{empresa['codigo'].lower()}@{DOMINIO}"
            creada = empresas.crear(db, EmpresaCreate(**empresa["datos"], correo=correo_empresa, contrasena=DEMO_CLAVE), admin)
            # Registrada a mediados de septiembre, antes de sus facturas
            db.query(Empresa).filter(Empresa.id == creada.id).update({Empresa.creado_en: datetime(2026, 9, 10 + e, 9, 30)})
            db.commit()
            print(f"[empresa]   {creada.razon_social} (id {creada.id}) NIT {creada.nit}")
            ciudad, depto = empresa["ciudad"]

            for b, (nombre_bodega, direccion, catalogo) in enumerate(empresa["bodegas"]):
                nombre, documento, telefono = BODEGUEROS[e * 2 + b]
                usuario_correo = f"{nombre.split()[0].lower().replace('ó', 'o').replace('á', 'a')}.{empresa['codigo'].lower()}@{DOMINIO}"
                u = usuarios.crear_usuario(UsuarioCreate(nombre=nombre, correo=usuario_correo, contrasena=DEMO_CLAVE,
                                                         rol_id=rol_bodeguero, empresa_id=creada.id, tipo_documento="CC",
                                                         numero_documento=documento, telefono=telefono), db, admin)
                bodegueros_ids.append(u.id)
                codigo = f"{empresa['codigo']}-{b + 1}"
                bodega = bodegas.crear(db, BodegaCreate(
                    nombre=nombre_bodega, codigo=codigo, direccion=direccion, ciudad=ciudad, departamento=depto,
                    telefono=empresa["datos"]["telefono"], correo=f"{codigo.lower()}@{DOMINIO}", recibe_nombre=nombre,
                    recibe_documento=documento, recibe_cargo="Jefe de bodega", recibe_telefono=telefono,
                    empresa_id=creada.id, bodeguero_id=u.id), admin)
                tipos_bodega = {t: (tipos.crear_tipo(TipoCreate(nombre=t, bodega_id=bodega.id), db, admin).id, productos)
                                for t, productos in catalogo.items()}
                bodegas_info.append((e, bodega.id, tipos_bodega))
                print(f"[bodeguero] {nombre} (id {u.id}) -> {nombre_bodega} (id {bodega.id}) con {', '.join(catalogo)}")

        clientes_ids = []
        for nombre, tipo_doc, documento, telefono, direccion, ciudad in CLIENTES:
            correo = f"cliente{len(clientes_ids) + 1:02d}@{DOMINIO}"
            u = usuarios.crear_usuario(UsuarioCreate(nombre=nombre, correo=correo, contrasena=DEMO_CLAVE, rol_id=rol_cliente,
                                                     tipo_documento=tipo_doc, numero_documento=documento, telefono=telefono,
                                                     direccion=direccion, ciudad=ciudad), db, admin)
            clientes_ids.append(u.id)
            print(f"[cliente]   {nombre} (id {u.id})")

        # 30 facturas: cada empresa 5 (alternando sus 2 bodegas), cada cliente 3 y cada estado 6
        firma = _firma_png()
        ahora = datetime.now().replace(microsecond=0)
        conteo = {estado: 0 for estado in ESTADOS}
        for i, emision in enumerate(_fechas_de_emision(ahora)):
            estado = ESTADOS[i % len(ESTADOS)]
            e, vuelta = i % 6, i // 6
            k = e * 2 + vuelta % 2  # bodega (y su bodeguero) de esa empresa
            _, bodega_id, tipos_bodega = bodegas_info[k]
            bodeguero, cliente = db.get(Usuario, bodegueros_ids[k]), clientes_ids[i % len(clientes_ids)]

            lineas = []
            for tipo in azar.sample(list(tipos_bodega), k=azar.randint(1, 3)):
                tipo_id, productos = tipos_bodega[tipo]
                descripcion, unidad, precio, iva = azar.choice(productos)
                lineas.append({"tipo_id": tipo_id, "descripcion": descripcion, "unidad_medida": unidad,
                               "cantidad": azar.choice([2, 4, 5, 6, 8, 10, 12, 15, 20, 24, 30]), "precio_unitario": precio,
                               "descuento_porcentaje": azar.choice([0, 0, 0, 3, 5]), "iva_porcentaje": iva})
            credito = i % 3 == 1
            datos = FacturaCreate(
                cliente_id=cliente, bodega_id=bodega_id, forma_pago="credito" if credito else "contado",
                medio_pago="transferencia" if credito else azar.choice(["efectivo", "tarjeta", "transferencia"]),
                fecha_vencimiento=(emision + timedelta(days=30)).date() if credito else None,
                observaciones=OBSERVACIONES[i % len(OBSERVACIONES)], detalle=lineas)

            pasos = iter(_pasos(emision, ahora))
            with mock.patch.object(facturas, "ahora", lambda: next(pasos)):
                factura = facturas.crear_factura(datos, db, bodeguero)
                fid = factura["id"]
                if estado != "emitida":
                    facturas.entregar_factura(fid, db, bodeguero)
                if estado in ("firmada", "recibida"):
                    facturas.aceptar_factura(FirmaIn(firma=firma), fid, db, db.get(Usuario, cliente))
                if estado == "rechazada":
                    motivo = MOTIVOS_RECHAZO[conteo["rechazada"] % len(MOTIVOS_RECHAZO)]
                    facturas.rechazar_factura(RechazoIn(motivo_rechazo=motivo), fid, db, db.get(Usuario, cliente))
                if estado == "recibida":
                    facturas.recibir_factura(fid, db, bodeguero)
            # La auditoría de la factura, con la misma fecha de emisión
            db.query(Orden).filter(Orden.id == fid).update({Orden.creado_en: emision})
            db.commit()
            conteo[estado] += 1
            print(f"[factura]   {factura['numero']} (id {fid}) {emision:%Y-%m-%d} {EMPRESAS[e]['datos']['razon_social']} "
                  f"-> {CLIENTES[i % len(CLIENTES)][0]}: {estado}")

        print(f"Listo. Facturas por estado: {conteo}")
        print(f"Contraseña de todos los usuarios de demostración: la de DEMO_CLAVE en app/config/seed_demo.py "
              f"(correos @{DOMINIO})")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
