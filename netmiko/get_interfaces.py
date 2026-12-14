
from netmiko import ConnectHandler
from getpass import getpass
import yaml

# Read the Ansible inventory
with open("ansible/inventory.yml") as file:
    inventory = yaml.safe_load(file)

password = getpass("Enter SSH password: ")

total = 0
passed = 0

# Loop through each group in the inventory
for group in inventory["all"]["children"].values():

    # Loop through each switch
    for hostname, device in group["hosts"].items():

        total += 1

        print("\n" + "=" * 70)
        print(f"DEVICE: {hostname}")
        print(f"IP ADDRESS: {device['ansible_host']}")
        print("=" * 70)

        try:
            # Connect to the switch
            connection = ConnectHandler(
                device_type="cisco_ios",
                host=device["ansible_host"],
                username="admin",
                password=password,
                secret=password
            )

            try:
                connection.enable()

                # Retrieve configurations
                config = connection.send_command("show running-config")
                status = connection.send_command("show interfaces status")

                # Print the running configuration
                print("\nRUNNING CONFIGURATION")
                print(config)

                # Print the interface status table
                print("\nINTERFACE STATUS")
                print(status)

                # Check that both commands returned valid output
                if (
                    "hostname " in config
                    and "Status" in status
                    and "% Invalid input" not in config
                    and "% Invalid input" not in status
                ):
                    passed += 1
                    print("\nRetrieval: PASS")
                else:
                    print("\nRetrieval: FAIL")

            finally:
                connection.disconnect()

        except Exception as error:
            print(f"Retrieval: FAIL - {error}")

# Print the final report
print("\n" + "=" * 50)
print("NETWORK REFRESH - RETRIEVAL REPORT")
print("=" * 50)

print(f"Total switches:  {total}")
print(f"Passed:          {passed}")
print(f"Failed:          {total - passed}")

if total > 0:
    print(f"Success rate:    {passed / total * 100:.0f}%")

if total > 0 and passed == total:
    print("Retrieval status: READY")
else:
    print("Retrieval status: NOT READY")
