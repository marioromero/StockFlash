# Administración de estaciones POS — POSSTATION-001

## 1. Nombre
Estaciones POS y vinculación de dispositivo.

## 2. Para qué sirve
Identificar cada puesto de trabajo por sucursal y asociarlo con un navegador.

## 3. Quién puede usarla
Administradores con `settings.manage` en la sucursal activa, módulo POS habilitado. Licencia de solo lectura impide cambios.

## 4. Cómo acceder
Panel principal → Estaciones POS (`/settings/pos-stations`).

## 5. Cómo utilizarla
Registra código, nombre, sucursal y perfil de impresora opcional. Abre la ficha, selecciona Vincular este navegador y confirma. Revoca el dispositivo cuando deje de usarse.

## 6. Opciones
Listar, buscar, filtrar, registrar, editar, activar/desactivar, vincular y revocar. Perfiles 58 mm, 80 mm o A4.

## 7. Reglas y limitaciones
Código único e inmutable; vincular reemplaza el token anterior. Cambiar sucursal o desactivar invalida la vinculación. No se muestra el token. La cookie identifica el dispositivo, nunca autentica al usuario. No crea ventas, abre caja ni imprime.

## 8. Resultados esperados
Estación registrada y estado del dispositivo vinculado/sin vincular visible en la ficha.

## 9. Errores frecuentes
Código repetido, sucursal fuera del alcance, estación inactiva, POS deshabilitado, licencia de solo lectura o vinculación revocada. Corregir según el mensaje; no compartir claves.

## 10. Ejemplo
Registrar una estación con código CAJA-01 en una sucursal autorizada y vincular el navegador del puesto. Un cambio de equipo requiere una vinculación nueva.

Estado: código verificado (173df95; 15/15 gates, QA independiente y CI 2/2). Sin despliegue, MariaDB ni navegador real verificados.
