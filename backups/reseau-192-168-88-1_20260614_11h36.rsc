# jun/14/2026 11:36:17 by RouterOS 6.49.13
# software id = 2UD6-VQ04
#
# model = RBD52G-5HacD2HnD
# serial number = HGP09PWBMXP
/interface bridge
add name=bridge-lan
/interface wireless
set [ find default-name=wlan1 ] disabled=no frequency=2462 mode=ap-bridge \
    ssid=samsoum
set [ find default-name=wlan2 ] band=5ghz-a/n/ac disabled=no mode=\
    station-pseudobridge ssid="Co-living 1er" wireless-protocol=\
    nv2-nstreme-802.11
/interface list
add name=WAN
add name=LAN
/interface wireless security-profiles
set [ find default=yes ] authentication-types=wpa-psk,wpa2-psk group-ciphers=\
    tkip,aes-ccm mode=dynamic-keys supplicant-identity=MikroTik \
    unicast-ciphers=tkip,aes-ccm wpa-pre-shared-key=MA,vuidssWttRpL54! \
    wpa2-pre-shared-key=MA,vuidssWttRpL54!
/ip pool
add name=dhcp ranges=192.168.88.3-192.168.88.254
add name=dhcp_pool1 ranges=192.168.88.2-192.168.88.254
add name=pool-ether3 ranges=192.168.88.100-192.168.88.200
/ip dhcp-server
add address-pool=dhcp_pool1 disabled=no interface=bridge-lan name=dhcp1
/interface bridge port
add bridge=bridge-lan interface=ether3
add bridge=bridge-lan interface=ether2
add bridge=bridge-lan interface=ether4
add bridge=bridge-lan interface=ether5
/interface list member
add interface=wlan2 list=WAN
add list=LAN
/ip address
add address=192.168.88.1/24 interface=bridge-lan network=192.168.88.0
add address=192.168.1.1/24 interface=ether1 network=192.168.1.0
add address=192.168.88.5/24 interface=ether3 network=192.168.88.0
/ip dhcp-client
add disabled=no interface=wlan2
/ip dhcp-server network
add address=192.168.88.0/24 gateway=192.168.88.1 netmask=24 next-server=\
    192.168.88.252
add address=255.255.255.0/24 dns-server=8.8.8.8 gateway=255.255.255.0
/ip dns
set allow-remote-requests=yes servers=8.8.8.8
/ip firewall filter
add action=accept chain=input protocol=icmp
add action=accept chain=input protocol=icmp
add action=accept chain=input protocol=icmp
add action=accept chain=input protocol=icmp
add action=accept chain=input protocol=icmp
add action=accept chain=input protocol=icmp
add action=accept chain=input protocol=icmp
add action=accept chain=input protocol=icmp
add action=accept chain=input protocol=icmp
/ip firewall nat
add action=masquerade chain=srcnat out-interface=wlan2
/ip route
add distance=1 gateway=192.168.1.254
add distance=1 gateway=192.168.1.254
add distance=1 gateway=192.168.1.254
add distance=1 gateway=192.168.1.254
add distance=1 gateway=192.168.1.254
add distance=1 gateway=192.168.1.254
add distance=1 gateway=192.168.1.254
add distance=1 gateway=192.168.1.254
add distance=1 gateway=192.168.1.254
add distance=1 dst-address=192.168.10.0/24 gateway=192.168.10.22
/ip tftp
add req-filename=GenConf2030SG_05101.txt
/snmp
set enabled=yes
/system clock
set time-zone-name=Europe/Paris
/system identity
set name=RT-LABO
