// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

contract Anchor {
    mapping(bytes32 => uint256) public anchoredAt;
    mapping(bytes32 => string) public metadataOf;

    event Anchored(bytes32 indexed hash, uint256 indexed blockNumber, string metadata);

    function anchor(bytes32 hash, string calldata metadata) external {
        require(anchoredAt[hash] == 0, "Already anchored");
        anchoredAt[hash] = block.number;
        metadataOf[hash] = metadata;
        emit Anchored(hash, block.number, metadata);
    }

    function exists(bytes32 hash) external view returns (bool) {
        return anchoredAt[hash] != 0;
    }
}
