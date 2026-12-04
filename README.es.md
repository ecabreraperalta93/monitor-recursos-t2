# Monitor de Recursos T2

Monitor de recursos en la barra para **Macs con el chip Apple T2 que corren Linux**: un icono de bandeja por módulo (CPU, GPU, RAM, disco, red, batería, vatios, sensores) y, al hacer clic, un popup con anillos, gráficas y detalles. También controla los **ventiladores** (automático, porcentaje manual por ventilador o 100 %) y muestra el **consumo en vatios**, con una estimación por aplicación.

English: [README.md](README.md)

> Proyecto independiente, escrito desde cero. Se inspira en el aspecto de monitores de barra de macOS de código abierto como [Stats](https://github.com/exelban/stats) (MIT), pero no contiene su código ni sus gráficos y no tiene relación con ellos.

**Estado: probado en un solo equipo** - MacBookPro16,1 (16", 2019), CachyOS x86_64, kernels `7.2.9-2-cachyos` y `7.3.0-4-cachyos`, KDE Plasma 6.7 en Wayland, octubre de 2026. Lo que no se verificó está en [Lo que se probó y lo que no](#lo-que-se-probó-y-lo-que-no).

## Qué incluye

| Módulo | Muestra |
| --- | --- |
| CPU | anillos de uso, historial, reparto usuario/sistema, frecuencia, carga media, procesos principales, interruptor de CPU Turbo |
| GPU | GPU dedicada (AMD con `amdgpu`; NVIDIA con `nvidia-smi`, sin probar): uso, VRAM, consumo; **y la GPU integrada Intel**: actividad, frecuencia, consumo |
| RAM | uso, presión (PSI), caché, swap, procesos principales |
| Disco | uso, velocidad de lectura/escritura e historial |
| Red | bajada/subida e historial, interfaz, IP local |
| Batería | porcentaje (`charge_now / charge_full`), salud, ciclos, voltaje, corriente, potencia |
| Consumo (vatios) | potencia total del sistema, entrada del cargador, CPU, RAM, GPU dedicada y **vatios estimados por aplicación** |
| Sensores | ~50 temperaturas del SMC agrupadas (CPU / GPU / batería / almacenamiento / sistema) y **control de ventiladores** |
| Reloj | hora y calendario (desactivado en la barra por defecto) |

Modos de ventilador, independientes por ventilador: **Automático** (firmware), **Manual** (deslizador 0-100 %), **Frío** (100 %).

### Los vatios por aplicación son una estimación

Linux no tiene un medidor de consumo por proceso. La app reparte los vatios medidos del procesador entre las aplicaciones según su uso de CPU, y los de la GPU según su uso de GPU (se lee de `/proc/<pid>/fdinfo`, solo de tus procesos). El consumo en reposo se reparte entre las aplicaciones activas, así que una cuota exagera lo que cuesta una app sobre un equipo en reposo; lo que no es CPU ni GPU (pantalla, SSD, ventiladores) no se asigna a nadie.

## Windows

Hay una versión para Windows del monitor: la misma idea de un icono de bandeja por módulo con un popup al hacer clic, para cualquier PC con Windows 10/11 (no hace falta hardware de Apple). Es una interfaz aparte (`app/monitor_t2/win/`, iconos con `pystray`, popups dibujados con Pillow y mostrados con Tk) que comparte la capa de datos con la app de Linux.

**Instalación:** descarga `MonitorDeRecursos.exe` de la [última versión](https://github.com/ecabreraperalta93/monitor-recursos-t2/releases/latest) y ejecútalo. No hay instalador: es un único archivo portátil. El menú del icono (clic derecho) tiene «Iniciar con Windows» para arrancarlo con la sesión. Los ajustes están en `%APPDATA%\monitor-t2\config.json` y el registro en `%APPDATA%\monitor-t2\monitor-t2.log`.

- **El archivo no está firmado**, así que Windows SmartScreen muestra «Windows protegió su PC» la primera vez (Más información > Ejecutar de todas formas), y algunos antivirus marcan los ejecutables de PyInstaller sin firmar. Si prefieres, ejecútalo desde el código: instala Python 3.12 o superior, `pip install psutil Pillow pystray` y, desde la carpeta `app`, `python -m monitor_t2.win`.
- **Windows 11 esconde los iconos nuevos** en el desbordamiento «^»: arrástralos a la barra de tareas para que se vean siempre. Clic derecho > «Módulos en la barra» elige qué módulos tienen icono.

| Módulo | En Windows |
| --- | --- |
| CPU | uso, historial, reparto usuario/sistema, frecuencia, tiempo activo, procesos principales |
| GPU | uso del adaptador más activo (contadores de rendimiento de Windows) y su memoria en uso; NVIDIA con `nvidia-smi` si está |
| RAM, Disco, Red | como en Linux (el swap es el archivo de paginación) |
| Batería | porcentaje, tiempo restante, potencia de carga/descarga, voltaje, salud y ciclos si el firmware los informa (WMI) |
| Reloj | hora y fecha |

**No disponible en Windows:** control de ventiladores, temperaturas, el interruptor de CPU Turbo y el módulo de vatios (vatios por aplicación). Windows no tiene una interfaz genérica para eso; haría falta un controlador como LibreHardwareMonitor, que este proyecto no usa.

## Requisitos

- Un Mac con **chip T2** y un controlador del SMC de Apple en el kernel: `applesmc_t2` (kernels de t2linux hasta el 7.2) o `macsmc_hwmon` (incluido en el propio kernel desde el 7.3). Cualquiera de los dos da los archivos de ventiladores, temperaturas y potencia en `/sys/class/hwmon/`; la app detecta cuál tienes.
- **Arch Linux o derivadas** (el paquete es un `PKGBUILD`): CachyOS, EndeavourOS, Manjaro...
- **KDE Plasma** en Wayland (los iconos usan el protocolo StatusNotifierItem; los popups usan `gtk-layer-shell`).
- Dependencias que instala `makepkg`: `python`, `python-gobject`, `python-cairo`, `python-psutil`, `gtk3`, `gtk-layer-shell`, `systemd`.

### ¿Funciona en otros sistemas?

| Sistema | Qué esperar | Probado |
| --- | --- | --- |
| MacBookPro16,1 + CachyOS + KDE Wayland | Todo lo anterior | Sí |
| Otros Mac con T2 (mismos controladores del SMC) | Probablemente todo; los nombres de sensores están escritos para el 16,1 y las claves desconocidas salen sin traducir | No |
| Mac Intel sin T2 (`applesmc` estándar) | Mismos nombres de archivo, así que podría funcionar | No |
| PC que no son Apple, con Linux | El monitor básico (CPU, RAM, disco, red, batería, GPU AMD) probablemente funcione; sin el SMC de Apple no hay ventiladores ni vatios | No |
| Windows 10/11, cualquier hardware | Ver [Windows](#windows): CPU, GPU, RAM, disco, red, batería, reloj | En parte (ver abajo) |
| GNOME | La bandeja necesita una extensión AppIndicator; los popups no se anclan | No |
| Apple Silicon (Asahi) | No soportado | No |

## Instalación

```bash
sudo pacman -S --needed base-devel git
git clone https://github.com/ecabreraperalta93/monitor-recursos-t2.git
cd monitor-recursos-t2
makepkg -si
```

`makepkg -si` pide tu contraseña de sudo, instala las dependencias y el paquete, y activa el servicio `monitor-t2-fand` (el ayudante root para ventiladores y lecturas de potencia). Después abre la app desde el menú de aplicaciones («Monitor de Recursos T2») o ejecuta:

```bash
monitor-t2
```

Los iconos aparecen en la bandeja de Plasma. Los ajustes (intervalo, tema, qué módulos van en la barra, inicio con la sesión) se abren desde el engranaje de cualquier popup o desde la entrada del menú, y se guardan en `~/.config/monitor-t2/config.json`.

Para reiniciar la app tras una actualización:

```bash
pkill -f "python3 -m monitor_t2"; setsid monitor-t2 >/dev/null 2>&1 &
```

Para comprobar la instalación (solo lectura):

```bash
./scripts/check.sh
```

## El ayudante root (`monitor-t2-fand`)

Los ventiladores, las claves de potencia del SMC y los contadores de energía RAPL requieren root, así que un pequeño servicio de systemd hace ese trabajo:

- Escucha en `/run/monitor-t2/fand.sock`. El archivo del socket es escribible por todos a propósito; **cada conexión se comprueba con `SO_PEERCRED` y solo se atiende a root y a miembros de `wheel`**. Cambia `GROUP` en `app/monitor-t2-fand` si tu usuario no está en `wheel`.
- La velocidad de los ventiladores siempre se limita al mínimo y máximo que informa el SMC.
- Si el CPU llega a 95 °C, el servicio pone todos los ventiladores al máximo (y conserva el modo elegido para retomarlo al enfriarse).
- Al detenerse el servicio, devuelve los ventiladores a automático.
- Se cierra al arrancar si no existe el archivo `fan1_manual` (sin SMC de Apple).

**Úsalo bajo tu responsabilidad.** El servicio escribe en controles de hardware como root. No dejes los ventiladores por debajo de lo que tu equipo necesita.

## Control de ventiladores en el kernel 7.3 o posterior

El kernel 7.3 sustituyó `applesmc_t2` por los controladores `macsmc_*`. Leer sensores, vatios y batería funciona sin tocar nada, pero el controlador solo acepta escribir la velocidad de los ventiladores si su parámetro `fan_control` está activado, y el kernel lo marca como **inseguro** (el SMC no hace comprobaciones propias; esta app limita cada velocidad al mínimo y máximo que informa el controlador y fuerza el máximo a 95 °C). Hasta que lo actives, los ventiladores quedan en automático y el popup de Sensores muestra cómo hacerlo:

```bash
echo 1 | sudo tee /sys/module/macsmc_hwmon/parameters/fan_control
```

Dura hasta el próximo reinicio. Para que sea permanente, una opción es un archivo `/etc/modprobe.d/macsmc-fan.conf` con `options macsmc_hwmon fan_control=1` (puede hacer falta regenerar el initramfs). Ni el cambio en caliente ni el archivo permanente los ha probado aún el autor.

## Lo que se probó y lo que no

Probado en el equipo de referencia (con la versión local anterior de este mismo código, antes del cambio de nombre):

- Instalación con `makepkg -si`; el servicio arranca y el socket responde.
- Iconos de bandeja registrados en Plasma (7 en ese momento, antes del módulo de vatios); los popups se abren anclados al panel.
- El ventilador 1 en manual a 3500 RPM llegó a ~3500 RPM en unos 12 s; volver a automático funcionó; pedir 999999 RPM se recortó al máximo.
- Lecturas reales con el servicio: potencia del sistema desde el SMC `PSTR` (unos 32 W), paquete de CPU desde `PCPT`, RAPL package/core/uncore/dram, potencia de la GPU dedicada desde `amdgpu`.
- Vatios por aplicación con esas lecturas reales, usando un proceso de prueba que consume CPU.
- Porcentaje de batería: el `capacity` del kernel es relativo a la capacidad de *diseño* y marcaba 84 % con la batería llena; la app usa `charge_now / charge_full`.

La versión de Windows, probada en un ejecutor de Windows de GitHub Actions (una máquina virtual sin batería ni GPU): las lecturas, el dibujo de todos los popups e iconos, la apertura de un popup junto a la barra de tareas (captura revisada a ojo), la creación de los iconos de bandeja y el arranque del `.exe` empaquetado. **No probado en hardware Windows real:** los lectores de batería y de GPU (solo su análisis con datos de ejemplo), cómo se ven los iconos en una barra de tareas real, varios monitores, el escalado de alta densidad, Windows 10, el interruptor «Iniciar con Windows» y el tema claro.

No probado, o no repetido tras los últimos cambios:

- **Escrituras reales a los ventiladores en el kernel 7.3** (requiere `fan_control` activado y root). Se probó leer todo en el 7.3 y la lógica del servicio con escrituras simuladas; mover los ventiladores no.

- **La versión 1.1.0 instalada desde su propio paquete.** Una compilación anterior del paquete renombrado (`monitor-t2` 1.0.0-1) sí se instaló y funcionó: el servicio `monitor-t2-fand` estaba activo y la app leía vatios reales de él. Los cambios de la 1.1.0 se ejecutaron después desde la carpeta del repositorio, no desde un paquete instalado. La migración de ajustes solo se probó con un directorio personal temporal.
- El seguro de 95 °C tras corregirlo (una versión anterior volvía a automático y hacía que el modo «Frío» se apagara solo a los ~10 s).
- El ventilador 2 por separado, el modo «Manual» con el deslizador de porcentaje desde el popup, suspender/reanudar con ventiladores en manual, inicio con la sesión, Fahrenheit.
- El interruptor de CPU Turbo (escribe `/sys/devices/system/cpu/intel_pstate/no_turbo` a través del servicio).
- Los popups de GPU, Disco y Reloj solo se renderizaron fuera de pantalla.
- NVIDIA, cualquier otro modelo de Mac, cualquier otro escritorio.

## Desinstalar

```bash
sudo pacman -Rns monitor-t2     # también desactiva el servicio monitor-t2-fand
rm -r ~/.config/monitor-t2
```

Si un ventilador queda fuera de automático: `echo 0 | sudo tee /sys/class/hwmon/hwmon*/device/fan*_manual`.

## Cómo se hizo

Ver [docs/HOW-IT-WAS-BUILT.md](docs/HOW-IT-WAS-BUILT.md) (en inglés): qué interfaz de Linux sustituye cada lectura de macOS y las trampas encontradas en KDE con Wayland.

## Licencia

MIT - ver [LICENSE](LICENSE).
