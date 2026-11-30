# Datos de demostración: 2 empresas, 4 bodegueros, 4 bodegas (con sus tipos), 4 clientes y 16 facturas en estados variados.
# Se ejecuta a mano con: python -m app.config.seed_demo   (antes hay que haber corrido python -m app.config.seed)
# Usa los mismos servicios de la API (validaciones, numeración por empresa, totales, CUFE y auditoría).
# Si ya existe alguna de las empresas de demostración, no hace nada.
import base64
import struct
import zlib
from datetime import date, datetime, timedelta
from unittest import mock

import app.modulos  # noqa: F401  (registra todos los modelos)
from app.config.database import SessionLocal
from app.modulos.bodegas import services as bodegas
from app.modulos.bodegas.schemas import BodegaCreate
from app.modulos.empresas import services as empresas
from app.modulos.empresas.models import Empresa
from app.modulos.empresas.schemas import EmpresaCreate
from app.modulos.facturas import services as facturas
from app.modulos.facturas.schemas import FacturaCreate, FirmaIn, RechazoIn
from app.modulos.roles.models import Rol
from app.modulos.tipos import services as tipos
from app.modulos.tipos.schemas import TipoCreate
from app.modulos.usuarios import services as usuarios
from app.modulos.usuarios.models import Usuario
from app.modulos.usuarios.schemas import UsuarioCreate

DEMO_CLAVE = "Demo12345*"  # contraseña de todos los usuarios de demostración (empresas, bodegueros y clientes)

EMPRESAS = [
    {"razon_social": "Distribuidora Andina S.A.S.", "nit": "900456789-3", "telefono": "6017451200",
     "direccion": "Calle 80 # 68-45, Bogotá", "representante": "Ana Torres", "correo": "andina@demo-entrega.com"},
    {"razon_social": "Lácteos del Valle S.A.S.", "nit": "901234567-8", "telefono": "6023894500",
     "direccion": "Carrera 1 # 47-20, Cali", "representante": "Ricardo Salazar", "correo": "lacteosvalle@demo-entrega.com"},
]

# (empresa, nombre, correo, documento, teléfono)
BODEGUEROS = [
    (0, "Carlos Ramírez", "carlos.ramirez@demo-entrega.com", "1032456781", "3104567812"),
    (0, "Diana López", "diana.lopez@demo-entrega.com", "1032456782", "3115678923"),
    (1, "Jorge Martínez", "jorge.martinez@demo-entrega.com", "1032456783", "3126789034"),
    (1, "Paula Herrera", "paula.herrera@demo-entrega.com", "1032456784", "3137890145"),
]

# Una bodega por bodeguero: (nombre, código, dirección, ciudad, departamento, teléfono, quién recibe, su documento, cargo, tipos)
BODEGAS = [
    ("Bodega Andina Norte", "AND-NORTE", "Autopista Norte # 170-30", "Bogotá", "Cundinamarca", "6016781100",
     "Luis Peña", "79456123", "Jefe de bodega", ["Arroz", "Aceite", "Granos"]),
    ("Bodega Andina Sur", "AND-SUR", "Avenida Boyacá # 38-12 Sur", "Bogotá", "Cundinamarca", "6017892200",
     "Marta Rojas", "52789456", "Coordinadora logística", ["Azúcar", "Café", "Harinas"]),
    ("Bodega Valle Cali", "VAL-CALI", "Calle 15 # 32-200, Acopi", "Cali", "Valle del Cauca", "6026903300",
     "Hernán Ocampo", "16789234", "Jefe de despachos", ["Leche", "Queso", "Yogur"]),
    ("Bodega Valle Palmira", "VAL-PALMIRA", "Kilómetro 3 vía Palmira-Cali", "Palmira", "Valle del Cauca", "6022714400",
     "Gloria Vélez", "31456987", "Auxiliar de bodega", ["Mantequilla", "Kumis", "Arequipe"]),
]

# (nombre, correo, tipo de documento, documento, teléfono, dirección, ciudad)
CLIENTES = [
    ("María Fernanda Gómez", "mafe.gomez@demo-entrega.com", "CC", "52345678", "3201234567", "Carrera 15 # 93-60", "Bogotá"),
    ("Supermercado El Ahorro", "compras.elahorro@demo-entrega.com", "NIT", "800987654", "6014567890",
     "Calle 13 # 68-90", "Bogotá"),
    ("Andrés Castillo", "andres.castillo@demo-entrega.com", "CC", "94512378", "3157654321", "Avenida 6N # 25-40", "Cali"),
    ("Tienda La Esquina", "tienda.laesquina@demo-entrega.com", "CE", "456789123", "3009876543", "Calle 30 # 28-15", "Palmira"),
]

MOTIVO_MAL_ESTADO = "Producto llegó en mal estado: empaques rotos y humedad en las cajas"

# 16 facturas, 4 por bodeguero: (bodeguero, cliente, hace cuántos días se emitió, estado final, forma de pago,
# observaciones, motivo de rechazo, líneas [(tipo, descripción, unidad, cantidad, precio, descuento %, IVA %)])
FACTURAS = [
    # Carlos Ramírez - Bodega Andina Norte
    (0, 0, 27, "recibida", "contado", "Entregar en portería, horario de 8 a 12.", None,
     [("Arroz", "Arroz blanco premium 500 g", "UND", 48, 3200, 0, 5), ("Aceite", "Aceite de girasol 1 L", "UND", 24, 9800, 0, 19)]),
    (0, 1, 21, "rechazada", "credito", "Pedido mensual del supermercado. Llamar antes de llegar.", MOTIVO_MAL_ESTADO,
     [("Granos", "Fríjol cargamanto 1 kg", "UND", 60, 8900, 5, 5), ("Arroz", "Arroz integral 1 kg", "UND", 40, 5600, 5, 5)]),
    (0, 2, 9, "entregada", "contado", "Cliente pide factura física además de la electrónica.", None,
     [("Aceite", "Aceite de oliva extra virgen 500 ml", "UND", 12, 24500, 0, 19)]),
    (0, 3, 2, "emitida", "contado", None, None,
     [("Granos", "Lenteja 500 g", "UND", 36, 4200, 0, 5), ("Arroz", "Arroz blanco premium 500 g", "UND", 24, 3200, 0, 5)]),
    # Diana López - Bodega Andina Sur
    (1, 1, 25, "recibida", "credito", "Descargar por la rampa 3 del supermercado.", None,
     [("Azúcar", "Azúcar refinada 2,5 kg", "UND", 50, 11500, 3, 5), ("Café", "Café molido tradicional 500 g", "UND", 30, 15900, 3, 5)]),
    (1, 0, 18, "rechazada", "contado", "Entregar a nombre de María Fernanda.", "producto llegó en mal estado: empaques rotos y humedad en las cajas",
     [("Harinas", "Harina de trigo 1 kg", "UND", 20, 3900, 0, 5)]),
    (1, 3, 12, "firmada", "contado", "Pago contra entrega en efectivo.", None,
     [("Café", "Café tostado en grano 1 kg", "UND", 10, 32000, 0, 5), ("Azúcar", "Panela pulverizada 1 kg", "UND", 15, 6200, 0, 0)]),
    (1, 2, 1, "emitida", "credito", "Pendiente confirmar dirección de entrega.", None,
     [("Harinas", "Harina de maíz precocida 1 kg", "UND", 40, 4300, 0, 5)]),
    # Jorge Martínez - Bodega Valle Cali
    (2, 2, 26, "recibida", "contado", "Mantener cadena de frío durante el transporte.", None,
     [("Leche", "Leche entera 1 L bolsa", "UND", 120, 3600, 0, 0), ("Yogur", "Yogur de fresa 1 L", "UND", 24, 7900, 0, 19)]),
    (2, 3, 20, "rechazada", "contado", "Entregar antes de las 10 a. m.", "Llegaron 12 unidades menos de queso de las que se pidieron",
     [("Queso", "Queso campesino 500 g", "UND", 36, 11200, 0, 0)]),
    (2, 1, 14, "recibida", "credito", "Pedido quincenal. Factura a 30 días.", None,
     [("Leche", "Leche deslactosada 1 L", "UND", 200, 4100, 8, 0), ("Queso", "Queso doble crema 1 kg", "UND", 40, 21500, 8, 0)]),
    (2, 0, 6, "entregada", "contado", None, None,
     [("Yogur", "Yogur griego natural 500 g", "UND", 18, 8900, 0, 19)]),
    # Paula Herrera - Bodega Valle Palmira
    (3, 1, 24, "rechazada", "credito", "Revisar fechas de vencimiento antes de despachar.",
     "La mercancía venía con fecha de vencimiento muy cercana, menos de 5 días",
     [("Kumis", "Kumis natural 1 L", "UND", 60, 6800, 0, 19), ("Arequipe", "Arequipe 250 g", "UND", 48, 5200, 0, 19)]),
    (3, 2, 16, "firmada", "contado", "Cliente nuevo: verificar documento al entregar.", None,
     [("Mantequilla", "Mantequilla con sal 250 g", "UND", 30, 7400, 0, 19)]),
    (3, 3, 8, "entregada", "contado", "Entregar en la bodega trasera de la tienda.", None,
     [("Arequipe", "Arequipe 500 g", "UND", 24, 9600, 0, 19), ("Kumis", "Kumis con fresa 200 ml", "UND", 48, 2100, 0, 19)]),
    (3, 0, 4, "recibida", "contado", "Pedido urgente.", None,
     [("Mantequilla", "Mantequilla sin sal 500 g", "UND", 12, 13900, 0, 19)]),
]


def _firma_png() -> str:
    """Una firma de ejemplo: un PNG pequeño (trazo diagonal) en base64 con el prefijo que exige la API."""
    ancho, alto = 60, 20
    filas = b"".join(b"\x00" + bytes(0 if abs(y * 3 - x) < 2 else 255 for x in range(ancho)) for y in range(alto))

    def bloque(tipo, datos):
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + bloque(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 0, 0, 0, 0))
           + bloque(b"IDAT", zlib.compress(filas)) + bloque(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode()


def _rol(db, nombre) -> Rol:
    return db.query(Rol).filter(Rol.nombre == nombre).one()


def _usuario(db, usuario_id) -> Usuario:
    return db.get(Usuario, usuario_id)


def main():
    db = SessionLocal()
    try:
        if db.query(Empresa).filter(Empresa.nit.in_([e["nit"].split("-")[0] for e in EMPRESAS])).first():
            print("Los datos de demostración ya existen: no se hizo nada.")
            return
        admin = db.query(Usuario).filter(Usuario.correo == "admin@entrega.com").one()
        rol_bodeguero, rol_cliente = _rol(db, "bodeguero").id, _rol(db, "cliente").id

        empresas_ids = []
        for datos in EMPRESAS:
            empresa = empresas.crear(db, EmpresaCreate(**datos, contrasena=DEMO_CLAVE), admin)
            empresas_ids.append(empresa.id)
            print(f"[empresa]   {empresa.razon_social} (id {empresa.id})")

        bodegueros_ids = []
        for e, nombre, correo, documento, telefono in BODEGUEROS:
            u = usuarios.crear_usuario(UsuarioCreate(nombre=nombre, correo=correo, contrasena=DEMO_CLAVE, rol_id=rol_bodeguero,
                                                     empresa_id=empresas_ids[e], tipo_documento="CC", numero_documento=documento,
                                                     telefono=telefono), db, admin)
            bodegueros_ids.append(u.id)
            print(f"[bodeguero] {nombre} (id {u.id})")

        bodegas_ids, tipos_ids = [], []
        for i, (nombre, codigo, direccion, ciudad, depto, telefono, recibe, documento, cargo, nombres_tipos) in enumerate(BODEGAS):
            e = BODEGUEROS[i][0]
            b = bodegas.crear(db, BodegaCreate(nombre=nombre, codigo=codigo, direccion=direccion, ciudad=ciudad, departamento=depto,
                                               telefono=telefono, correo=f"{codigo.lower()}@demo-entrega.com", recibe_nombre=recibe,
                                               recibe_documento=documento, recibe_cargo=cargo, recibe_telefono=BODEGUEROS[i][4],
                                               empresa_id=empresas_ids[e], bodeguero_id=bodegueros_ids[i]), admin)
            bodegas_ids.append(b.id)
            tipos_ids.append({t: tipos.crear_tipo(TipoCreate(nombre=t, bodega_id=b.id), db, admin).id for t in nombres_tipos})
            print(f"[bodega]    {nombre} (id {b.id}) con tipos {', '.join(nombres_tipos)}")

        clientes_ids = []
        for nombre, correo, tipo_doc, documento, telefono, direccion, ciudad in CLIENTES:
            u = usuarios.crear_usuario(UsuarioCreate(nombre=nombre, correo=correo, contrasena=DEMO_CLAVE, rol_id=rol_cliente,
                                                     tipo_documento=tipo_doc, numero_documento=documento, telefono=telefono,
                                                     direccion=direccion, ciudad=ciudad), db, admin)
            clientes_ids.append(u.id)
            print(f"[cliente]   {nombre} (id {u.id})")

        # Las fechas de cada paso se fijan "hacia atrás" para que el periodo tenga movimiento en varios días
        firma = _firma_png()
        hoy = datetime.now().replace(microsecond=0)
        for b, c, dias, estado, forma_pago, observaciones, motivo, lineas in FACTURAS:
            emision = (hoy - timedelta(days=dias)).replace(hour=8 + dias % 8, minute=(dias * 7) % 60, second=0)
            pasos = iter([emision + timedelta(days=d, hours=h) for d, h in ((0, 0), (1, 2), (1, 9), (2, 4))])
            datos = FacturaCreate(
                cliente_id=clientes_ids[c], bodega_id=bodegas_ids[b], forma_pago=forma_pago,
                medio_pago="transferencia" if forma_pago == "credito" else ("efectivo" if dias % 2 else "tarjeta"),
                fecha_vencimiento=(emision + timedelta(days=30)).date() if forma_pago == "credito" else None,
                observaciones=observaciones,
                detalle=[{"tipo_id": tipos_ids[b][t], "descripcion": d, "unidad_medida": u, "cantidad": q, "precio_unitario": p,
                          "descuento_porcentaje": desc, "iva_porcentaje": iva} for t, d, u, q, p, desc, iva in lineas])
            with mock.patch.object(facturas, "ahora", lambda: next(pasos)):
                factura = facturas.crear_factura(datos, db, _usuario(db, bodegueros_ids[b]))
                fid = factura["id"]
                if estado != "emitida":
                    facturas.entregar_factura(fid, db, _usuario(db, bodegueros_ids[b]))
                if estado in ("firmada", "recibida"):
                    facturas.aceptar_factura(FirmaIn(firma=firma), fid, db, _usuario(db, clientes_ids[c]))
                if estado == "rechazada":
                    facturas.rechazar_factura(RechazoIn(motivo_rechazo=motivo), fid, db, _usuario(db, clientes_ids[c]))
                if estado == "recibida":
                    facturas.recibir_factura(fid, db, _usuario(db, bodegueros_ids[b]))
            print(f"[factura]   {factura['numero']} (id {fid}) {BODEGUEROS[b][1]} -> {CLIENTES[c][0]}: {estado}")

        print(f"Listo. Contraseña de todos los usuarios de demostración: la de DEMO_CLAVE en {__file__}")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
