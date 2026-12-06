/*
 * kanca.c — Deluder'ın Frida yerine LD_PRELOAD ile Termux karşılığı.
 *
 * Deluder, Frida ile hedef sürecin send/recv ve SSL_read/SSL_write çağrılarını yakalar.
 * Frida başka bir sürece bağlanmak için root (ptrace) ister. Burada aynı fonksiyonları
 * süreç kendimiz başlatırken LD_PRELOAD ile değiştiriyoruz: root gerekmez, ama yalnızca
 * trafik.py'nin başlattığı programlar (ve onların alt süreçleri) izlenir.
 *
 * Her yakalanan parça KANCA_FD ortam değişkenindeki AF_UNIX SOCK_SEQPACKET soketine
 * tek mesaj olarak gönderilir: 36 baytlık başlık + en çok 4000 bayt veri.
 * Yalnızca AF_INET/AF_INET6 soketleri (ve SSL) kaydedilir; yerel soketler atlanır.
 *
 * Derleme (trafik.py kendisi yapar):
 *   clang -shared -fPIC -O2 -o kanca.so kanca.c -ldl
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <netinet/in.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <unistd.h>

#pragma pack(push, 1)
struct baslik {
    uint32_t sihir;     /* 'KNCA' */
    uint32_t pid;
    int32_t fd;
    uint8_t yon;        /* 0 giden, 1 gelen */
    uint8_t tur;        /* 0 düz soket, 1 SSL (şifre çözülmüş) */
    uint16_t uzunluk;
    uint16_t port;      /* karşı tarafın portu */
    uint8_t aile;       /* 4, 6 ya da 0 (bilinmiyor) */
    uint8_t bos;
    uint8_t adres[16];
};
#pragma pack(pop)

#define SIHIR 0x41434E4Bu
#define PARCA 4000

static int cikis = -1;
static __thread int koruma = 0;
static ssize_t (*g_send)(int, const void *, size_t, int);
static ssize_t (*g_recv)(int, void *, size_t, int);
static ssize_t (*g_sendto)(int, const void *, size_t, int, const struct sockaddr *, socklen_t);
static ssize_t (*g_recvfrom)(int, void *, size_t, int, struct sockaddr *, socklen_t *);
static int (*g_ssl_read)(void *, void *, int);
static int (*g_ssl_write)(void *, const void *, int);
static int (*g_ssl_read_ex)(void *, void *, size_t, size_t *);
static int (*g_ssl_write_ex)(void *, const void *, size_t, size_t *);
static int (*g_ssl_get_fd)(const void *);

__attribute__((constructor)) static void basla(void) {
    const char *e = getenv("KANCA_FD");
    if (e && *e) cikis = atoi(e);
    g_send = dlsym(RTLD_NEXT, "send");
    g_recv = dlsym(RTLD_NEXT, "recv");
    g_sendto = dlsym(RTLD_NEXT, "sendto");
    g_recvfrom = dlsym(RTLD_NEXT, "recvfrom");
}

static void adres_yaz(struct baslik *b, const struct sockaddr *sa) {
    if (!sa) return;
    if (sa->sa_family == AF_INET) {
        const struct sockaddr_in *a = (const void *)sa;
        b->aile = 4;
        b->port = ntohs(a->sin_port);
        memcpy(b->adres, &a->sin_addr, 4);
    } else if (sa->sa_family == AF_INET6) {
        const struct sockaddr_in6 *a = (const void *)sa;
        b->aile = 6;
        b->port = ntohs(a->sin6_port);
        memcpy(b->adres, &a->sin6_addr, 16);
    }
}

/* fd bir ağ soketi mi? Değilse 0. Karşı adresi başlığa yazar. */
static int ag_soketi(int fd, struct baslik *b, const struct sockaddr *verilen) {
    struct sockaddr_storage ss;
    socklen_t n = sizeof ss;
    if (fd < 0 || getsockname(fd, (struct sockaddr *)&ss, &n) < 0) return 0;
    if (ss.ss_family != AF_INET && ss.ss_family != AF_INET6) return 0;
    if (verilen) {
        adres_yaz(b, verilen);
    } else {
        n = sizeof ss;
        if (getpeername(fd, (struct sockaddr *)&ss, &n) == 0) adres_yaz(b, (struct sockaddr *)&ss);
    }
    return 1;
}

static void kaydet(int fd, int yon, int tur, const void *veri, ssize_t n, const struct sockaddr *adr) {
    if (cikis < 0 || n <= 0 || fd == cikis || !g_send) return;
    int eski = errno;
    struct baslik b;
    memset(&b, 0, sizeof b);
    if (!ag_soketi(fd, &b, adr) && tur == 0) { errno = eski; return; }
    b.sihir = SIHIR;
    b.pid = (uint32_t)getpid();
    b.fd = fd;
    b.yon = (uint8_t)yon;
    b.tur = (uint8_t)tur;
    unsigned char tampon[sizeof(struct baslik) + PARCA];
    const unsigned char *p = veri;
    while (n > 0) {
        size_t k = n > PARCA ? PARCA : (size_t)n;
        b.uzunluk = (uint16_t)k;
        memcpy(tampon, &b, sizeof b);
        memcpy(tampon + sizeof b, p, k);
        if (g_send(cikis, tampon, sizeof b + k, MSG_NOSIGNAL) < 0) { cikis = -1; break; }  /* okuyucu kapandı */
        p += k;
        n -= (ssize_t)k;
    }
    errno = eski;
}

ssize_t send(int fd, const void *buf, size_t len, int flags) {
    if (!g_send) g_send = dlsym(RTLD_NEXT, "send");
    if (koruma) return g_send(fd, buf, len, flags);
    koruma = 1;
    ssize_t r = g_send(fd, buf, len, flags);
    if (r > 0) kaydet(fd, 0, 0, buf, r, NULL);
    koruma = 0;
    return r;
}

ssize_t recv(int fd, void *buf, size_t len, int flags) {
    if (!g_recv) g_recv = dlsym(RTLD_NEXT, "recv");
    if (koruma) return g_recv(fd, buf, len, flags);
    koruma = 1;
    ssize_t r = g_recv(fd, buf, len, flags);
    if (r > 0 && !(flags & MSG_PEEK)) kaydet(fd, 1, 0, buf, r, NULL);
    koruma = 0;
    return r;
}

ssize_t sendto(int fd, const void *buf, size_t len, int flags, const struct sockaddr *to, socklen_t tolen) {
    if (!g_sendto) g_sendto = dlsym(RTLD_NEXT, "sendto");
    if (koruma) return g_sendto(fd, buf, len, flags, to, tolen);
    koruma = 1;
    ssize_t r = g_sendto(fd, buf, len, flags, to, tolen);
    if (r > 0) kaydet(fd, 0, 0, buf, r, to);
    koruma = 0;
    return r;
}

ssize_t recvfrom(int fd, void *buf, size_t len, int flags, struct sockaddr *from, socklen_t *fromlen) {
    if (!g_recvfrom) g_recvfrom = dlsym(RTLD_NEXT, "recvfrom");
    if (koruma) return g_recvfrom(fd, buf, len, flags, from, fromlen);
    koruma = 1;
    ssize_t r = g_recvfrom(fd, buf, len, flags, from, fromlen);
    if (r > 0 && !(flags & MSG_PEEK)) kaydet(fd, 1, 0, buf, r, (from && fromlen && *fromlen) ? from : NULL);
    koruma = 0;
    return r;
}

static int ssl_fd(void *ssl) {
    if (!g_ssl_get_fd) g_ssl_get_fd = dlsym(RTLD_NEXT, "SSL_get_fd");
    return g_ssl_get_fd ? g_ssl_get_fd(ssl) : -1;
}

int SSL_write(void *ssl, const void *buf, int num) {
    if (!g_ssl_write) g_ssl_write = dlsym(RTLD_NEXT, "SSL_write");
    if (koruma) return g_ssl_write(ssl, buf, num);
    koruma = 1;
    int r = g_ssl_write(ssl, buf, num);
    if (r > 0) kaydet(ssl_fd(ssl), 0, 1, buf, r, NULL);
    koruma = 0;
    return r;
}

int SSL_read(void *ssl, void *buf, int num) {
    if (!g_ssl_read) g_ssl_read = dlsym(RTLD_NEXT, "SSL_read");
    if (koruma) return g_ssl_read(ssl, buf, num);
    koruma = 1;
    int r = g_ssl_read(ssl, buf, num);
    if (r > 0) kaydet(ssl_fd(ssl), 1, 1, buf, r, NULL);
    koruma = 0;
    return r;
}

int SSL_write_ex(void *ssl, const void *buf, size_t num, size_t *yazilan) {
    if (!g_ssl_write_ex) g_ssl_write_ex = dlsym(RTLD_NEXT, "SSL_write_ex");
    if (koruma) return g_ssl_write_ex(ssl, buf, num, yazilan);
    koruma = 1;
    int r = g_ssl_write_ex(ssl, buf, num, yazilan);
    if (r == 1 && yazilan && *yazilan) kaydet(ssl_fd(ssl), 0, 1, buf, (ssize_t)*yazilan, NULL);
    koruma = 0;
    return r;
}

int SSL_read_ex(void *ssl, void *buf, size_t num, size_t *okunan) {
    if (!g_ssl_read_ex) g_ssl_read_ex = dlsym(RTLD_NEXT, "SSL_read_ex");
    if (koruma) return g_ssl_read_ex(ssl, buf, num, okunan);
    koruma = 1;
    int r = g_ssl_read_ex(ssl, buf, num, okunan);
    if (r == 1 && okunan && *okunan) kaydet(ssl_fd(ssl), 1, 1, buf, (ssize_t)*okunan, NULL);
    koruma = 0;
    return r;
}
