#! /bin/bash

curl -x socks5://127.0.0.1:40000 https://ifconfig.me/ip -w "
Lookup time:\t\t%{time_namelookup}s
Connect time:\t\t%{time_connect}s 
AppConnect time (SSL):\t%{time_appconnect}s 
PreTransfer time:\t%{time_pretransfer}s 
StartTransfer time:\t%{time_starttransfer}s 
Total time:\t\t%{time_total}s "
